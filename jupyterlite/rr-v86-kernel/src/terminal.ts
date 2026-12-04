import type { ServerConnection, Terminal } from '@jupyterlab/services';
import { Signal } from '@lumino/signaling';

import type { SandboxManager } from './kernel';

/**
 * A JupyterLab terminal session backed by a shell in the v86 guest (guest/rr_terminal_server.py, port 9101).
 * One connection is one shell. If the virtual machine is restarted (kernel restart restores the snapshot), the
 * connection opens a new shell.
 */
export class SandboxTerminalConnection implements Terminal.ITerminalConnection {
  constructor(options: {
    model: Terminal.IModel;
    manager: SandboxManager;
    serverSettings: ServerConnection.ISettings;
    cwd?: string;
    onDisposed: (c: SandboxTerminalConnection) => void;
  }) {
    this.model = options.model;
    this.name = options.model.name;
    this.serverSettings = options.serverSettings;
    this._manager = options.manager;
    this._cwd = options.cwd || '';
    this._onDisposed = options.onDisposed;
    this._removeRestart = this._manager.onRestart(() => {
      // Kernel restart restored the snapshot: the old shell is gone
      const old = this._conn;
      this._conn = null;
      if (old) {
        old.close();
      }
      void this._connect(true);
    });
    void this._connect(false);
  }

  readonly model: Terminal.IModel;
  readonly name: string;
  readonly serverSettings: ServerConnection.ISettings;

  get messageReceived(): Signal<this, Terminal.IMessage> {
    return this._messageReceived;
  }

  get connectionStatus(): Terminal.ConnectionStatus {
    return this._status;
  }

  get connectionStatusChanged(): Signal<this, Terminal.ConnectionStatus> {
    return this._statusChanged;
  }

  get disposed(): Signal<this, void> {
    return this._disposed;
  }

  get isDisposed(): boolean {
    return this._isDisposed;
  }

  send(message: Terminal.IMessage): void {
    const content = message.content || [];
    if (message.type === 'set_size') {
      this._rows = Number(content[0]) || this._rows;
      this._cols = Number(content[1]) || this._cols;
      this._sendGuest({ type: 'resize', rows: this._rows, cols: this._cols });
    } else if (message.type === 'stdin') {
      this._sendGuest({ type: 'stdin', data: String(content[0] ?? '') });
    }
  }

  async reconnect(): Promise<void> {
    if (this._conn) {
      const old = this._conn;
      this._conn = null;
      old.close();
    }
    await this._connect(false);
  }

  async shutdown(): Promise<void> {
    this.dispose();
  }

  dispose(): void {
    if (this._isDisposed) {
      return;
    }
    this._isDisposed = true;
    this._removeRestart();
    if (this._conn) {
      this._conn.close();
      this._conn = null;
    }
    this._setStatus('disconnected');
    this._disposed.emit();
    this._onDisposed(this);
    Signal.clearData(this);
  }

  private _sendGuest(msg: any): void {
    if (this._conn && !this._conn.closed) {
      try {
        this._conn.send(msg);
      } catch (e) {
        // closed in the meantime; the close handler reconnects
      }
    }
  }

  private async _connect(restarted: boolean): Promise<void> {
    if (this._isDisposed) {
      return;
    }
    const gen = ++this._gen;
    this._setStatus('connecting');
    let conn: any;
    try {
      const sandbox = await this._manager.get();
      conn = await sandbox.terminal(this._rows, this._cols, this._cwd);
    } catch (e) {
      console.error('rr-v86-kernel: could not open a terminal in the sandbox', e);
      if (!this._isDisposed && gen === this._gen) {
        this._emit('\r\n[Could not open a terminal in the robot sandbox]\r\n');
        this._setStatus('disconnected');
      }
      return;
    }
    if (this._isDisposed || gen !== this._gen) {
      // Disposed, or a newer connection attempt (sandbox restart) superseded this one
      conn.close();
      return;
    }
    this._conn = conn;
    let exited = false;
    conn.onMessage((msg: any) => {
      if (msg.type === 'stdout') {
        this._emit(msg.data);
      } else if (msg.type === 'exit') {
        exited = true;
      }
    });
    conn.onClose(() => {
      if (this._conn !== conn || this._isDisposed) {
        return;
      }
      this._conn = null;
      if (exited) {
        // The user ended the shell (exit / Ctrl-D)
        this._messageReceived.emit({ type: 'disconnect', content: [] });
        this.dispose();
      } else {
        // The virtual machine was restarted (kernel restart): start a new shell
        void this._connect(true);
      }
    });
    this._setStatus('connected');
    if (restarted) {
      this._emit('\r\n\x1b[33m[The robot sandbox was restarted: new shell]\x1b[0m\r\n');
    }
  }

  private _emit(text: string): void {
    this._messageReceived.emit({ type: 'stdout', content: [text] });
  }

  private _setStatus(status: Terminal.ConnectionStatus): void {
    if (status !== this._status) {
      this._status = status;
      this._statusChanged.emit(status);
    }
  }

  private _manager: SandboxManager;
  private _cwd: string;
  private _rows = 24;
  private _cols = 80;
  private _conn: any = null;
  private _gen = 0;
  private _status: Terminal.ConnectionStatus = 'connecting';
  private _isDisposed = false;
  private _onDisposed: (c: SandboxTerminalConnection) => void;
  private _removeRestart: () => void;
  private _messageReceived = new Signal<this, Terminal.IMessage>(this);
  private _statusChanged = new Signal<this, Terminal.ConnectionStatus>(this);
  private _disposed = new Signal<this, void>(this);
}

/** Terminal manager for JupyterLite: terminals are shells in the robot sandbox virtual machine */
export class SandboxTerminalManager implements Terminal.IManager {
  constructor(getManager: () => SandboxManager, serverSettings: ServerConnection.ISettings) {
    this._getManager = getManager;
    this.serverSettings = serverSettings;
  }

  readonly serverSettings: ServerConnection.ISettings;
  readonly isReady = true;
  readonly ready: Promise<void> = Promise.resolve();

  get isActive(): boolean {
    return true;
  }

  get isDisposed(): boolean {
    return this._isDisposed;
  }

  get disposed(): Signal<this, void> {
    return this._disposed;
  }

  get runningChanged(): Signal<this, Terminal.IModel[]> {
    return this._runningChanged;
  }

  get connectionFailure(): Signal<this, ServerConnection.NetworkError> {
    return this._connectionFailure;
  }

  isAvailable(): boolean {
    return true;
  }

  running(): IterableIterator<Terminal.IModel> {
    return [...this._connections.values()].map(c => c.model)[Symbol.iterator]();
  }

  async refreshRunning(): Promise<void> {
    // The list is kept locally
  }

  async startNew(options: Terminal.ITerminal.IOptions = {}): Promise<Terminal.ITerminalConnection> {
    let name = options.name;
    if (!name || this._connections.has(name)) {
      while (this._connections.has(String(this._next))) {
        this._next++;
      }
      name = String(this._next++);
    }
    return this._create({ name }, options.cwd);
  }

  connectTo(
    options: Omit<Terminal.ITerminalConnection.IOptions, 'serverSettings'>
  ): Terminal.ITerminalConnection {
    const existing = this._connections.get(options.model.name);
    if (existing && !existing.isDisposed) {
      return existing;
    }
    return this._create(options.model);
  }

  async shutdown(name: string): Promise<void> {
    const c = this._connections.get(name);
    if (c) {
      c.dispose();
    }
  }

  async shutdownAll(): Promise<void> {
    for (const c of [...this._connections.values()]) {
      c.dispose();
    }
  }

  dispose(): void {
    if (this._isDisposed) {
      return;
    }
    void this.shutdownAll();
    this._isDisposed = true;
    this._disposed.emit();
    Signal.clearData(this);
  }

  private _create(model: Terminal.IModel, cwd?: string): SandboxTerminalConnection {
    const conn = new SandboxTerminalConnection({
      model,
      manager: this._getManager(),
      serverSettings: this.serverSettings,
      cwd,
      onDisposed: c => {
        if (this._connections.get(c.name) === c) {
          this._connections.delete(c.name);
          this._emitRunning();
        }
      }
    });
    this._connections.set(model.name, conn);
    this._emitRunning();
    return conn;
  }

  private _emitRunning(): void {
    if (!this._isDisposed) {
      this._runningChanged.emit([...this.running()]);
    }
  }

  private _getManager: () => SandboxManager;
  private _connections = new Map<string, SandboxTerminalConnection>();
  private _next = 1;
  private _isDisposed = false;
  private _disposed = new Signal<this, void>(this);
  private _runningChanged = new Signal<this, Terminal.IModel[]>(this);
  private _connectionFailure = new Signal<this, ServerConnection.NetworkError>(this);
}
