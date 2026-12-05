import type { Contents, KernelMessage } from '@jupyterlab/services';
import { BaseKernel, IKernel } from '@jupyterlite/services';

import { FileSync } from './filesync';

// bridge.js is copied from web/rrsandbox/bridge.js at build time
// @ts-ignore
import { RRSandbox, startReynardBroadcastRelay, startUr5eBroadcastRelay } from './bridge.js';

/** Which simulation the virtual machine runs: its snapshot and the robot panel relay */
export type SandboxProfile = 'reynard' | 'ur5e';

const PROFILE_STATE_FILES: Record<SandboxProfile, string> = {
  reynard: 'rrsandbox-state.bin.zst',
  ur5e: 'rrsandbox-ur5e-state.bin.zst'
};

/**
 * The v86 virtual machine is shared by all kernels of the page with the same profile: it needs hundreds of MB of
 * memory. A kernel restart restarts the virtual machine from the saved snapshot.
 */
export class SandboxManager {
  constructor(base: string, profile: SandboxProfile = 'reynard') {
    this._base = base;
    this.profile = profile;
  }

  readonly profile: SandboxProfile;

  onStatus: ((status: string) => void) | null = null;

  get(): Promise<any> {
    if (!this._sandbox) {
      this._sandbox = this._start();
    }
    return this._sandbox;
  }

  async restart(): Promise<any> {
    // Replace the promise synchronously so get() never returns the machine being destroyed
    const old = this._sandbox;
    const relay = this._relay;
    this._relay = null;
    this._sandbox = (async () => {
      if (old) {
        try {
          (await old).destroy();
        } catch (e) {
          // ignore a failed start
        }
      }
      if (relay) {
        relay.close();
      }
      return this._start();
    })();
    for (const cb of [...this._restartListeners]) {
      try {
        cb();
      } catch (e) {
        console.error(e);
      }
    }
    return this._sandbox;
  }

  /** Called when the virtual machine is restarted (all guest processes and connections are gone) */
  onRestart(cb: () => void): () => void {
    this._restartListeners.add(cb);
    return () => this._restartListeners.delete(cb);
  }

  private async _start(): Promise<any> {
    const sandbox = new RRSandbox({
      base: this._base,
      stateFile: PROFILE_STATE_FILES[this.profile],
      onStatus: (s: string) => {
        console.info('rr-v86-kernel:', s);
        if (this.onStatus) {
          this.onStatus(s);
        }
      }
    });
    await sandbox.start();
    const startRelay = this.profile === 'ur5e' ? startUr5eBroadcastRelay : startReynardBroadcastRelay;
    startRelay(sandbox)
      .then((bc: any) => {
        this._relay = bc;
      })
      .catch((e: any) => console.error('rr-v86-kernel: robot panel relay failed', e));
    return sandbox;
  }

  private _base: string;
  private _sandbox: Promise<any> | null = null;
  private _relay: BroadcastChannel | null = null;
  private _restartListeners = new Set<() => void>();
}

export namespace RRV86Kernel {
  export interface IOptions extends IKernel.IOptions {
    manager: SandboxManager;
    restart: boolean;
    contents?: Contents.IManager;
  }
}

/**
 * A JupyterLite kernel that forwards Jupyter messages to rr_kernel_runner.py running in the v86 guest.
 */
export class RRV86Kernel extends BaseKernel {
  constructor(options: RRV86Kernel.IOptions) {
    super(options);
    this._manager = options.manager;
    if (options.contents) {
      this._sync = new FileSync(options.contents, options.location);
    }
    this._ready = this._init(options.restart);
  }

  get ready(): Promise<void> {
    return this._ready;
  }

  private async _init(restart: boolean): Promise<void> {
    const sandbox = restart ? await this._manager.restart() : await this._manager.get();
    this._client = await sandbox.kernel();
    this._client.onOrphan = (msg: any) => this._forward(msg);
    await this._syncPush();
  }

  private async _syncPush(): Promise<void> {
    if (this._sync) {
      try {
        await this._sync.push(this._client);
      } catch (e) {
        console.warn('rr-v86-kernel: file sync failed', e);
      }
    }
  }

  private async _syncPull(): Promise<void> {
    if (this._sync && this._client && !this._client.closed) {
      try {
        await this._sync.pull(this._client);
      } catch (e) {
        console.warn('rr-v86-kernel: file sync failed', e);
      }
    }
  }

  /** Interrupt the running cell (sends SIGINT to the guest kernel runner) */
  interruptGuest(): void {
    if (this._client) {
      try {
        this._client.interrupt();
      } catch (e) {
        console.warn('rr-v86-kernel: interrupt failed', e);
      }
    }
  }

  dispose(): void {
    if (this.isDisposed) {
      return;
    }
    if (this._client) {
      try {
        this._client.close();
      } catch (e) {
        // ignore
      }
    }
    super.dispose();
  }

  private _forward(msg: any): void {
    switch (msg.type) {
      case 'stream':
        this.stream({ name: msg.name, text: msg.text });
        break;
      case 'display_data':
        if (msg.update) {
          this.updateDisplayData({
            data: msg.data,
            metadata: msg.metadata,
            transient: msg.transient
          });
        } else {
          this.displayData({
            data: msg.data,
            metadata: msg.metadata,
            transient: msg.transient
          });
        }
        break;
      case 'execute_result':
        this.publishExecuteResult({
          execution_count: this.executionCount,
          data: msg.data,
          metadata: msg.metadata
        });
        break;
      case 'error':
        this.publishExecuteError({
          ename: msg.ename,
          evalue: msg.evalue,
          traceback: msg.traceback
        });
        break;
      case 'clear_output':
        this.clearOutput({ wait: !!msg.wait });
        break;
      case 'input_request':
        this.inputRequest({ prompt: msg.prompt, password: !!msg.password });
        break;
    }
  }

  async kernelInfoRequest(): Promise<KernelMessage.IInfoReplyMsg['content']> {
    return {
      implementation: 'rr-v86',
      implementation_version: '0.1.0',
      language_info: {
        codemirror_mode: { name: 'python', version: 3 },
        file_extension: '.py',
        mimetype: 'text/x-python',
        name: 'python',
        nbconvert_exporter: 'python',
        pygments_lexer: 'ipython3',
        version: '3'
      },
      protocol_version: '5.3',
      status: 'ok',
      banner: 'Python with Robot Raconteur, running in a v86 Linux virtual machine in your browser',
      help_links: [
        {
          text: 'Robot Raconteur',
          url: 'https://robotraconteur.github.io/robotraconteur/'
        }
      ]
    };
  }

  /** Reconnect if the guest kernel process was restarted (for example after a crash) */
  private async _ensureClient(): Promise<any> {
    await this.ready;
    if (this._client.closed) {
      const sandbox = await this._manager.get();
      this._client = await sandbox.kernel();
      this._client.onOrphan = (msg: any) => this._forward(msg);
    }
    return this._client;
  }

  async executeRequest(
    content: KernelMessage.IExecuteRequestMsg['content']
  ): Promise<KernelMessage.IExecuteReplyMsg['content']> {
    const client = await this._ensureClient();
    await this._syncPush();
    let error: any = null;
    let reply: any;
    try {
      reply = await client.execute(
        content.code,
        (msg: any) => {
          if (msg.type === 'error') {
            error = msg;
          }
          this._forward(msg);
        },
        !!content.silent,
        content.allow_stdin !== false
      );
    } catch (e) {
      // The guest Python process died (for example a native crash); it is restarted automatically
      error = {
        ename: 'KernelDied',
        evalue: 'The Python process in the sandbox stopped and is being restarted. Variables were lost.',
        traceback: ['KernelDied: The Python process in the sandbox stopped and is being restarted.']
      };
      this._forward({ type: 'error', ...error });
      reply = { status: 'error' };
    }
    await this._syncPull();
    if (reply.status === 'ok') {
      return {
        status: 'ok',
        execution_count: this.executionCount,
        user_expressions: {}
      } as any;
    }
    return {
      status: 'error',
      execution_count: this.executionCount,
      ename: error ? error.ename : 'Error',
      evalue: error ? error.evalue : '',
      traceback: error ? error.traceback : []
    } as any;
  }

  async completeRequest(
    content: KernelMessage.ICompleteRequestMsg['content']
  ): Promise<KernelMessage.ICompleteReplyMsg['content']> {
    const client = await this._ensureClient();
    const r = await client.complete(content.code, content.cursor_pos);
    return {
      status: 'ok',
      matches: r.matches,
      cursor_start: r.cursor_start,
      cursor_end: r.cursor_end,
      metadata: {}
    };
  }

  async inspectRequest(
    content: KernelMessage.IInspectRequestMsg['content']
  ): Promise<KernelMessage.IInspectReplyMsg['content']> {
    const client = await this._ensureClient();
    const r = await client.inspect(content.code, content.cursor_pos, content.detail_level);
    return {
      status: 'ok',
      found: r.found,
      data: r.data,
      metadata: {}
    };
  }

  async isCompleteRequest(
    content: KernelMessage.IIsCompleteRequestMsg['content']
  ): Promise<KernelMessage.IIsCompleteReplyMsg['content']> {
    return { status: 'unknown' } as any;
  }

  async commInfoRequest(
    content: KernelMessage.ICommInfoRequestMsg['content']
  ): Promise<KernelMessage.ICommInfoReplyMsg['content']> {
    return { status: 'ok', comms: {} };
  }

  inputReply(content: KernelMessage.IInputReplyMsg['content']): void {
    if (this._client && !this._client.closed) {
      this._client.inputReply(content.status === 'ok' ? (content as any).value : '');
    }
  }

  async commOpen(msg: KernelMessage.ICommOpenMsg): Promise<void> {
    // comms (ipywidgets) are not supported yet
  }

  async commMsg(msg: KernelMessage.ICommMsgMsg): Promise<void> {
    // comms (ipywidgets) are not supported yet
  }

  async commClose(msg: KernelMessage.ICommCloseMsg): Promise<void> {
    // comms (ipywidgets) are not supported yet
  }

  private _manager: SandboxManager;
  private _sync: FileSync | null = null;
  private _client: any = null;
  private _ready: Promise<void>;
}
