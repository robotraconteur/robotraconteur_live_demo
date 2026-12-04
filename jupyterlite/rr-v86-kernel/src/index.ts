import { JupyterFrontEnd, JupyterFrontEndPlugin } from '@jupyterlab/application';
import { ICommandPalette, MainAreaWidget, Notification } from '@jupyterlab/apputils';
import { PageConfig, URLExt } from '@jupyterlab/coreutils';
import { IFrame } from '@jupyterlab/ui-components';
import { IServerSettings, ITerminalManager, ServerConnection, Terminal } from '@jupyterlab/services';
import type { ServiceManagerPlugin } from '@jupyterlab/services';
import { IKernelClient, IKernelSpecs } from '@jupyterlite/services';

import { RRV86Kernel, SandboxManager } from './kernel';
import { SandboxTerminalManager } from './terminal';

import '../style/index.css';

const PLUGIN_ID = 'rr-v86-kernel:plugin';
const KERNEL_NAME = 'python-rr-v86';
const OPEN_REYNARD = 'rr-v86-kernel:open-reynard';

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

// One virtual machine per page, shared by the kernels and the terminals
let sandboxManager: SandboxManager | null = null;
function getSandboxManager(): SandboxManager {
  if (!sandboxManager) {
    sandboxManager = new SandboxManager(sandboxBase());
  }
  return sandboxManager;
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
    const manager = getSandboxManager();

    // Boot progress as a JupyterLab notification
    let notificationId: string | null = null;
    manager.onStatus = (status: string) => {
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

    kernelspecs.register({
      spec: {
        name: KERNEL_NAME,
        display_name: 'Python (Robot Raconteur sandbox)',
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
        if (!reynardWidget || reynardWidget.isDisposed) {
          void app.commands.execute(OPEN_REYNARD);
        }
        return kernel;
      }
    });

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

    // Reynard the Robot GUI panel. Events come over a BroadcastChannel from the sandbox (same origin).
    let reynardWidget: MainAreaWidget<IFrame> | null = null;
    app.commands.addCommand(OPEN_REYNARD, {
      label: 'Open Reynard the Robot',
      caption: 'Show the Reynard the Robot simulation running in the browser sandbox',
      execute: () => {
        if (reynardWidget && !reynardWidget.isDisposed) {
          app.shell.activateById(reynardWidget.id);
          return;
        }
        const content = new IFrame({
          sandbox: ['allow-scripts', 'allow-same-origin']
        });
        content.url = reynardUrl;
        content.addClass('rr-reynard-panel');
        reynardWidget = new MainAreaWidget({ content });
        reynardWidget.id = 'rr-reynard-the-robot';
        reynardWidget.title.label = 'Reynard the Robot';
        reynardWidget.title.closable = true;
        app.shell.add(reynardWidget, 'main', { mode: 'split-right', activate: false });
      }
    });
    if (palette) {
      palette.addItem({ command: OPEN_REYNARD, category: 'Robot Raconteur' });
    }
  }
};

export default [plugin, terminalManagerPlugin];
