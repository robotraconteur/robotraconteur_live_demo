import { JupyterFrontEnd, JupyterFrontEndPlugin } from '@jupyterlab/application';
import { ICommandPalette, MainAreaWidget, Notification } from '@jupyterlab/apputils';
import { PageConfig, URLExt } from '@jupyterlab/coreutils';
import { IFrame } from '@jupyterlab/ui-components';
import { IServerSettings, ITerminalManager, ServerConnection, Terminal } from '@jupyterlab/services';
import type { ServiceManagerPlugin } from '@jupyterlab/services';
import { IKernelClient, IKernelSpecs } from '@jupyterlite/services';

import { RRV86Kernel, SandboxManager, SandboxProfile } from './kernel';
import { SandboxTerminalManager } from './terminal';

import '../style/index.css';

const PLUGIN_ID = 'rr-v86-kernel:plugin';
const KERNEL_NAME = 'python-rr-v86';
const KERNEL_NAME_UR5E = 'python-rr-v86-ur5e';
const OPEN_REYNARD = 'rr-v86-kernel:open-reynard';
const OPEN_UR5E = 'rr-v86-kernel:open-ur5e';

const LOGO =
  'data:image/svg+xml;base64,' +
  btoa(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="10" fill="#1d4f91"/>' +
      '<text x="32" y="42" font-size="28" text-anchor="middle" fill="white" font-family="sans-serif">RR</text></svg>'
  );

function pluginConfig(): any {
  return JSON.parse(PageConfig.getOption('litePluginSettings') || '{}')[PLUGIN_ID] || {};
}

function sandboxBase(): string {
  return URLExt.join(PageConfig.getBaseUrl(), pluginConfig().sandboxUrl || 'sandbox/');
}

// One virtual machine per profile, shared by its kernels. Terminals open in the machine of the most recently
// started kernel (Reynard if none).
const sandboxManagers = new Map<SandboxProfile, SandboxManager>();
let terminalProfile: SandboxProfile = 'reynard';
function getProfileManager(profile: SandboxProfile): SandboxManager {
  let m = sandboxManagers.get(profile);
  if (!m) {
    m = new SandboxManager(sandboxBase(), profile);
    sandboxManagers.set(profile, m);
  }
  return m;
}
function getSandboxManager(): SandboxManager {
  return getProfileManager(terminalProfile);
}

/** JupyterLab terminals are shells in the sandbox virtual machine */
const terminalManagerPlugin: ServiceManagerPlugin<Terminal.IManager> = {
  id: 'rr-v86-kernel:terminal-manager',
  description: 'Terminals running in the Robot Raconteur sandbox virtual machine',
  autoStart: true,
  provides: ITerminalManager,
  optional: [IServerSettings],
  activate: (_: null, serverSettings: ServerConnection.ISettings | null): Terminal.IManager => {
    return new SandboxTerminalManager(
      getSandboxManager,
      serverSettings ?? ServerConnection.makeSettings()
    );
  }
};

const plugin: JupyterFrontEndPlugin<void> = {
  id: PLUGIN_ID,
  description: 'Python + Robot Raconteur kernel running in a v86 Linux virtual machine',
  autoStart: true,
  requires: [IKernelSpecs],
  optional: [IKernelClient, ICommandPalette],
  activate: (
    app: JupyterFrontEnd,
    kernelspecs: IKernelSpecs,
    kernelClient: IKernelClient | null,
    palette: ICommandPalette | null
  ) => {
    const reynardUrl = URLExt.join(sandboxBase(), 'reynard/index.html');
    const ur5eUrl = URLExt.join(sandboxBase(), 'ur5e/index.html');

    // Boot progress as a JupyterLab notification
    let notificationId: string | null = null;
    const onStatus = (status: string) => {
      const ready = status === 'Ready';
      const message = ready ? 'Robot sandbox ready' : `Robot sandbox: ${status}`;
      if (notificationId === null) {
        notificationId = Notification.emit(message, ready ? 'success' : 'in-progress', {
          autoClose: ready ? 3000 : false
        });
      } else {
        Notification.update({
          id: notificationId,
          message,
          type: ready ? 'success' : 'in-progress',
          autoClose: ready ? 3000 : false
        });
      }
      if (ready) {
        notificationId = null;
      }
    };

    const kernels = new Map<string, RRV86Kernel>();
    const seenIds = new Set<string>();

    const registerKernel = (name: string, displayName: string, profile: SandboxProfile, panelCommand: string) => {
      const manager = getProfileManager(profile);
      manager.onStatus = onStatus;
      kernelspecs.register({
        spec: {
          name,
          display_name: displayName,
          language: 'python',
          argv: [],
          resources: {
            'logo-32x32': LOGO,
            'logo-64x64': LOGO
          }
        },
        create: async (options: any) => {
          const restart = seenIds.has(options.id);
          seenIds.add(options.id);
          terminalProfile = profile;
          const kernel = new RRV86Kernel({
            ...options,
            manager,
            restart,
            contents: app.serviceManager.contents
          });
          kernels.set(options.id, kernel);
          kernel.disposed.connect(() => {
            if (kernels.get(options.id) === kernel) {
              kernels.delete(options.id);
            }
          });
          const widget = panels.get(panelCommand);
          if (!widget || widget.isDisposed) {
            void app.commands.execute(panelCommand);
          }
          return kernel;
        }
      });
    };
    registerKernel(KERNEL_NAME, 'Python (Robot Raconteur sandbox)', 'reynard', OPEN_REYNARD);
    registerKernel(KERNEL_NAME_UR5E, 'Python (Robot Raconteur UR5e sandbox)', 'ur5e', OPEN_UR5E);

    // JupyterLite's interrupt only cancels queued cells; also interrupt the code running in the guest
    if (kernelClient) {
      const origInterrupt = kernelClient.interrupt.bind(kernelClient);
      kernelClient.interrupt = async (kernelId: string) => {
        const k = kernels.get(kernelId);
        if (k) {
          k.interruptGuest();
        }
        return origInterrupt(kernelId);
      };
    }

    // Robot panels (Reynard GUI, UR5e cell). Events come over a BroadcastChannel from the sandbox (same origin).
    const panels = new Map<string, MainAreaWidget<IFrame>>();
    const addPanelCommand = (command: string, label: string, caption: string, url: string, id: string,
                             title: string, cls: string) => {
      app.commands.addCommand(command, {
        label,
        caption,
        execute: () => {
          const existing = panels.get(command);
          if (existing && !existing.isDisposed) {
            app.shell.activateById(existing.id);
            return;
          }
          const content = new IFrame({
            sandbox: ['allow-scripts', 'allow-same-origin']
          });
          content.url = url;
          content.addClass(cls);
          const widget = new MainAreaWidget({ content });
          widget.id = id;
          widget.title.label = title;
          widget.title.closable = true;
          panels.set(command, widget);
          app.shell.add(widget, 'main', { mode: 'split-right', activate: false });
        }
      });
      if (palette) {
        palette.addItem({ command, category: 'Robot Raconteur' });
      }
    };
    addPanelCommand(OPEN_REYNARD, 'Open Reynard the Robot',
      'Show the Reynard the Robot simulation running in the browser sandbox', reynardUrl,
      'rr-reynard-the-robot', 'Reynard the Robot', 'rr-reynard-panel');
    addPanelCommand(OPEN_UR5E, 'Open the UR5e work cell',
      'Show the simulated UR5e, gripper and camera running in the browser sandbox', ur5eUrl,
      'rr-ur5e-cell', 'UR5e work cell', 'rr-ur5e-panel');
  }
};

export default [plugin, terminalManagerPlugin];
