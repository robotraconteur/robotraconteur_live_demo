// Robot Raconteur browser sandbox: runs an Alpine Linux guest in the v86 emulator and talks to the
// processes inside it over the v86 virtual network (JS-side TCP stack of the "fetch" network adapter).
//
//   guest port 9100  : rr_kernel_runner.py (newline-delimited JSON, see guest/rr_kernel_runner.py)
//   guest port 9101  : rr_terminal_server.py (shells on pseudo terminals)
//   guest port 9102  : rr_lang_runner.py (programs in other languages: Octave, Lua, TypeScript, Racket, ...)
//   guest port 29210 : reynard_sandbox.py GUI relay (newline-delimited JSON events)
//   guest port 29220 : ur5e_sandbox.py relay (UR5e page: robot state, blocks, camera frame requests)
//
// Everything runs in the user's browser; no server is needed besides static file hosting.

export const KERNEL_PORT = 9100;
export const REYNARD_RELAY_PORT = 29210;
export const TERMINAL_PORT = 9101;
export const UR5E_RELAY_PORT = 29220;
export const LANG_PORT = 9102;

/**
 * Client for guest/rr_lang_runner.py: runs a file from the guest work directory in another language. Its messages
 * (stream, error, execute_reply) have the same shape as the Python kernel's.
 */
export class LangClient {
    constructor(conn) {
        this.conn = conn;
        this.nextId = 1;
        this.pending = new Map();
        this.hello = null;
        this.states = {};
        this.onLangState = null;
        this.helloPromise = new Promise((resolve) => { this._resolveHello = resolve; });
        conn.onMessage((msg) => this._dispatch(msg));
        conn.onClose(() => {
            for (const p of this.pending.values()) p.reject(new Error("The language runner in the sandbox stopped"));
            this.pending.clear();
            if (this.onClose) this.onClose();
        });
    }

    get closed() {
        return this.conn.closed;
    }

    static async connect(adapter, port = LANG_PORT) {
        const conn = await JsonLineConnection.open(adapter, port);
        const client = new LangClient(conn);
        await client.helloPromise;
        return client;
    }

    /** {lang: {display, installed, prestart, state?}} as reported by the guest */
    get languages() {
        return (this.hello && this.hello.languages) || {};
    }

    _dispatch(msg) {
        if (msg.type === "hello") {
            this.hello = msg;
            for (const [lang, info] of Object.entries(msg.languages || {})) {
                if (info.state) this.states[lang] = info.state;
            }
            this._resolveHello(msg);
            return;
        }
        if (msg.type === "lang_state") {
            this.states[msg.lang] = msg.state;
            if (this.onLangState) this.onLangState(msg.lang, msg.state);
            return;
        }
        const p = this.pending.get(msg.id);
        if (!p) return;
        if (p.onMessage) p.onMessage(msg);
        if (msg.type === "execute_reply" || msg.type === "pong" || msg.type === "ready_reply") {
            this.pending.delete(msg.id);
            p.resolve(msg);
        }
    }

    _request(msg, onMessage) {
        const id = `l${this.nextId++}`;
        msg.id = id;
        return new Promise((resolve, reject) => {
            this.pending.set(id, { resolve, reject, onMessage });
            try {
                this.conn.send(msg);
            } catch (e) {
                this.pending.delete(id);
                reject(e);
            }
        });
    }

    /** Run a file (relative to /root/work) with the language's interpreter. Resolves with the execute_reply. */
    run(lang, path, onMessage) {
        return this._request({ type: "run", lang, path }, onMessage);
    }

    /** Text for the running program's standard input (include the "\n") */
    stdin(data, eof = false) {
        this.conn.send({ type: "stdin", data: String(data), eof });
    }

    interrupt() {
        this.conn.send({ type: "interrupt" });
    }

    ping() {
        return this._request({ type: "ping" });
    }

    /** Wait until a pre-started language process is ready (snapshot build). Resolves with its state. */
    async waitReady(lang, timeoutS = 600) {
        const r = await this._request({ type: "wait_ready", lang, timeout: timeoutS });
        return r.state;
    }
}

function defaultBase() {
    return new URL("../", import.meta.url).href;
}

/** Newline-delimited JSON over a v86 TCPConnection */
export class JsonLineConnection {
    constructor(conn) {
        this.conn = conn;
        this.decoder = new TextDecoder();
        this.encoder = new TextEncoder();
        this.buffer = "";
        this.handlers = new Set();
        this.closeHandlers = new Set();
        this.closed = false;
        conn.on("data", (data) => this._onData(data));
        const onClose = () => {
            if (this.closed) return;
            this.closed = true;
            for (const h of this.closeHandlers) h();
        };
        conn.on("close", onClose);
        conn.on("shutdown", onClose);
    }

    static open(adapter, port, timeoutMs = 10000) {
        return new Promise((resolve, reject) => {
            const conn = adapter.connect(port);
            const timer = setTimeout(() => reject(new Error(`timeout connecting to guest port ${port}`)), timeoutMs);
            conn.on("connect", () => {
                clearTimeout(timer);
                resolve(new JsonLineConnection(conn));
            });
            conn.on("close", () => {
                clearTimeout(timer);
                reject(new Error(`connection to guest port ${port} closed`));
            });
        });
    }

    _onData(data) {
        this.buffer += this.decoder.decode(data, { stream: true });
        let idx;
        while ((idx = this.buffer.indexOf("\n")) >= 0) {
            const line = this.buffer.slice(0, idx);
            this.buffer = this.buffer.slice(idx + 1);
            if (!line.trim()) continue;
            let msg;
            try {
                msg = JSON.parse(line);
            } catch (e) {
                console.warn("rrsandbox: bad JSON from guest", line);
                continue;
            }
            for (const h of this.handlers) h(msg);
        }
    }

    onMessage(h) {
        this.handlers.add(h);
        return () => this.handlers.delete(h);
    }

    onClose(h) {
        this.closeHandlers.add(h);
    }

    send(msg) {
        if (this.closed) throw new Error("connection closed");
        this.conn.write(this.encoder.encode(JSON.stringify(msg) + "\n"));
    }

    close() {
        if (!this.closed) {
            this.closed = true;
            this.conn.close();
        }
    }
}

/** Client for guest/rr_kernel_runner.py */
export class KernelClient {
    constructor(conn) {
        this.conn = conn;
        this.nextId = 1;
        this.pending = new Map();
        this.hello = null;
        this.helloPromise = new Promise((resolve) => { this._resolveHello = resolve; });
        conn.onMessage((msg) => this._dispatch(msg));
        conn.onClose(() => {
            // The guest kernel process exited (crash or restart): fail the outstanding requests
            for (const p of this.pending.values()) {
                p.reject(new Error("The Python kernel process in the sandbox stopped"));
            }
            this.pending.clear();
            if (this.onClose) this.onClose();
        });
    }

    get closed() {
        return this.conn.closed;
    }

    static async connect(adapter, port = KERNEL_PORT) {
        const conn = await JsonLineConnection.open(adapter, port);
        const client = new KernelClient(conn);
        await client.helloPromise;
        return client;
    }

    _dispatch(msg) {
        if (msg.type === "hello") {
            this.hello = msg;
            this._resolveHello(msg);
            return;
        }
        const p = this.pending.get(msg.id);
        if (!p) {
            // Output from a background thread after its cell finished: hand to the orphan handler
            if (this.onOrphan) this.onOrphan(msg);
            return;
        }
        if (p.onMessage) p.onMessage(msg);
        if (msg.type === "execute_reply" || msg.type === "complete_reply" || msg.type === "inspect_reply" ||
            msg.type === "pong" || msg.type === "file_reply") {
            this.pending.delete(msg.id);
            p.resolve(msg);
        }
    }

    _request(msg, onMessage) {
        const id = `r${this.nextId++}`;
        msg.id = id;
        return new Promise((resolve, reject) => {
            this.pending.set(id, { resolve, reject, onMessage });
            try {
                this.conn.send(msg);
            } catch (e) {
                this.pending.delete(id);
                reject(e);
            }
        });
    }

    /**
     * Execute code. onMessage receives stream/display_data/execute_result/error/clear_output messages.
     * Resolves with the execute_reply.
     */
    execute(code, onMessage, silent = false, allowStdin = false) {
        return this._request({ type: "execute", code, silent, allow_stdin: allowStdin }, onMessage);
    }

    /** Answer an input_request (input()/getpass()) sent during execute */
    inputReply(value) {
        this.conn.send({ type: "input_reply", value: String(value) });
    }

    complete(code, cursor_pos) {
        return this._request({ type: "complete", code, cursor_pos });
    }

    inspect(code, cursor_pos, detail_level = 0) {
        return this._request({ type: "inspect", code, cursor_pos, detail_level });
    }

    ping() {
        return this._request({ type: "ping" });
    }

    interrupt() {
        this.conn.send({ type: "interrupt" });
    }

    /** File sync with the guest work directory (/root/work). data is base64. */
    async putFile(path, data, mtime) {
        const r = await this._request({ type: "put_file", path, data, mtime });
        if (!r.ok) throw new Error(r.error);
    }

    /** Returns [[relative path, mtime (s), size], ...] */
    async listFiles() {
        const r = await this._request({ type: "list_files" });
        if (!r.ok) throw new Error(r.error);
        return r.files;
    }

    /** Returns base64 data */
    async getFile(path) {
        const r = await this._request({ type: "get_file", path });
        if (!r.ok) throw new Error(r.error);
        return r.data;
    }

    close() {
        this.conn.close();
    }
}

/** A TCP connection to the guest proxied through the v86 worker (same interface as v86 TCPConnection) */
class WorkerConnection {
    constructor(adapter, id) {
        this.adapter = adapter;
        this.id = id;
        this.handlers = {};
    }
    on(event, h) {
        (this.handlers[event] = this.handlers[event] || []).push(h);
    }
    emit(event, ...args) {
        for (const h of this.handlers[event] || []) h(...args);
    }
    write(data) {
        this.adapter.worker.postMessage({ cmd: "write", id: this.id, data });
    }
    close() {
        this.adapter.worker.postMessage({ cmd: "close", id: this.id });
        this.adapter.conns.delete(this.id);
    }
}

/** Mimics the v86 fetch network adapter API (connect, tcp_probe) for an emulator running in a worker */
class WorkerNetworkAdapter {
    constructor(worker) {
        this.worker = worker;
        this.nextId = 1;
        this.conns = new Map();
        this.probes = new Map();
    }
    _onMessage(m) {
        if (m.ev === "conn") {
            const c = this.conns.get(m.id);
            if (!c) return;
            if (m.type === "data") c.emit("data", m.data);
            else c.emit(m.type);
            if (m.type === "close" || m.type === "shutdown") this.conns.delete(m.id);
        } else if (m.ev === "probe") {
            const p = this.probes.get(m.id);
            this.probes.delete(m.id);
            if (p) p(m.result);
        }
    }
    connect(port) {
        const id = this.nextId++;
        const c = new WorkerConnection(this, id);
        this.conns.set(id, c);
        this.worker.postMessage({ cmd: "connect", id, port });
        return c;
    }
    tcp_probe(port) {
        const id = this.nextId++;
        return new Promise((resolve) => {
            this.probes.set(id, resolve);
            this.worker.postMessage({ cmd: "probe", id, port });
        });
    }
}

/** The v86 virtual machine running the Robot Raconteur sandbox */
export class RRSandbox {
    /**
     * @param {object} opts
     *   base: URL of the site root containing v86/, bios/ and images/ (default: parent of this module)
     *   memoryMB: guest memory (must match the saved state)
     *   useState: restore the saved snapshot instead of booting (default true)
     *   stateFile: snapshot file in images/ (default rrsandbox-state.bin.zst, the Reynard page; the UR5e page uses
     *              rrsandbox-ur5e-state.bin.zst)
     *   onStatus: callback(string) for progress messages
     *   onSerial: callback(string) for guest serial console output
     *   screenContainer: optional DOM element for the VGA screen (debugging, main thread mode only)
     *   worker: run the emulator in a Web Worker (default true when screenContainer is not set)
     */
    constructor(opts = {}) {
        this.base = opts.base || defaultBase();
        this.memoryMB = opts.memoryMB || 512;
        this.useState = opts.useState !== false;
        this.stateFile = opts.stateFile || "rrsandbox-state.bin.zst";
        this.onStatus = opts.onStatus || (() => {});
        this.onSerial = opts.onSerial || null;
        this.screenContainer = opts.screenContainer || null;
        this.useWorker = opts.worker !== undefined ? !!opts.worker : !this.screenContainer;
        this.emulator = null;
        this.worker = null;
        this._adapter = null;
        this._kernel = null;
    }

    url(path) {
        return new URL(path, this.base).href;
    }

    async _stateAvailable() {
        if (!this.useState) return false;
        try {
            const r = await fetch(this.url("images/" + this.stateFile), { method: "HEAD" });
            return r.ok;
        } catch (e) {
            return false;
        }
    }

    async start() {
        this.onStatus("Loading emulator...");
        const haveState = await this._stateAvailable();
        const config = {
            wasm_path: this.url("v86/v86.wasm"),
            memory_size: this.memoryMB * 1024 * 1024,
            vga_memory_size: 2 * 1024 * 1024,
            bios: { url: this.url("bios/seabios.bin") },
            vga_bios: { url: this.url("bios/vgabios.bin") },
            filesystem: {
                baseurl: this.url("images/rrsandbox-rootfs-flat/"),
                basefs: this.url("images/rrsandbox-fs.json"),
            },
            net_device: { type: "virtio", relay_url: "fetch" },
            preserve_mac_from_state_image: true,
            autostart: true,
            disable_keyboard: true,
            disable_mouse: true,
            disable_speaker: true,
        };
        if (this.screenContainer) {
            config.screen_container = this.screenContainer;
        }
        if (haveState) {
            this.onStatus("Restoring robot sandbox snapshot...");
            config.initial_state = { url: this.url("images/" + this.stateFile) };
        } else {
            this.onStatus("Booting Linux (no snapshot available, this takes a while)...");
            config.bzimage_initrd_from_filesystem = true;
            config.cmdline = "rw root=host9p rootfstype=9p rootflags=trans=virtio,cache=none modules=virtio_pci tsc=reliable console=ttyS0";
        }
        // Serial console text is tracked so a cold boot can wait for the login prompt: probing the network before
        // the guest's virtio-net driver is initialized crashes v86
        this._serialTail = "";
        this._bootDone = haveState;
        const userSerial = this.onSerial;
        this._onSerialText = (text) => {
            if (!this._bootDone) {
                this._serialTail = (this._serialTail + text).slice(-200);
                if (this._serialTail.includes("localhost:~# ") || this._serialTail.includes("login:")) this._bootDone = true;
            }
            if (userSerial) userSerial(text);
        };
        if (this.useWorker) {
            await this._startWorker(config);
        } else {
            const { V86 } = await import(/* webpackIgnore: true */ this.url("v86/libv86.mjs"));
            this.emulator = new V86(config);
            this._adapter = this.emulator.network_adapter;
            this.emulator.add_listener("serial0-output-byte", (b) => this._onSerialText(String.fromCharCode(b)));
            await new Promise((resolve) => this.emulator.add_listener("emulator-ready", resolve));
        }
        while (!this._bootDone) await new Promise((r) => setTimeout(r, 1000));
        this.onStatus("Waiting for Python kernel...");
        await this.waitForPort(KERNEL_PORT, 600000);
        this.onStatus("Ready");
        return this;
    }

    async _startWorker(config) {
        this.worker = new Worker(this.url("rrsandbox/v86_worker.js"), { type: "module" });
        const adapter = new WorkerNetworkAdapter(this.worker);
        this._adapter = adapter;
        await new Promise((resolve, reject) => {
            this.worker.onmessage = (e) => {
                const m = e.data;
                if (m.ev === "ready") resolve();
                else if (m.ev === "error") {
                    console.error("rrsandbox worker:", m.message);
                    reject(new Error(m.message));
                } else if (m.ev === "serial") {
                    this._onSerialText(m.text);
                } else adapter._onMessage(m);
            };
            this.worker.onerror = (e) => reject(new Error("v86 worker failed: " + (e.message || e)));
            this.worker.postMessage({ cmd: "start", libUrl: this.url("v86/libv86.mjs"), config, serial: true });
        });
    }

    get adapter() {
        return this._adapter;
    }

    async waitForPort(port, timeoutMs = 300000) {
        const t0 = performance.now();
        while (performance.now() - t0 < timeoutMs) {
            let open = false;
            try {
                open = await Promise.race([
                    this.adapter.tcp_probe(port),
                    new Promise((r) => setTimeout(() => r("timeout"), 30000)),
                ]);
            } catch (e) {
                open = false;
            }
            if (open === true) return true;
            await new Promise((r) => setTimeout(r, 1000));
        }
        throw new Error(`guest port ${port} did not open`);
    }

    async kernel() {
        if (!this._kernel || this._kernel.conn.closed) {
            // After a crash the guest service manager restarts the runner; wait for it to listen again
            await this.waitForPort(KERNEL_PORT, 600000);
            this._kernel = await KernelClient.connect(this.adapter, KERNEL_PORT);
        }
        return this._kernel;
    }

    /** Connect to the language runner (guest/rr_lang_runner.py) */
    async lang(timeoutMs = 300000) {
        if (!this._lang || this._lang.conn.closed) {
            await this.waitForPort(LANG_PORT, timeoutMs);
            this._lang = await LangClient.connect(this.adapter, LANG_PORT);
        }
        return this._lang;
    }

    /**
     * Open a shell on a pseudo terminal in the guest (guest/rr_terminal_server.py). Returns a JsonLineConnection;
     * send {type: "stdin", data} and {type: "resize", rows, cols}, receive {type: "stdout", data} and {type: "exit"}.
     */
    async terminal(rows = 24, cols = 80, cwd = "") {
        await this.waitForPort(TERMINAL_PORT, 300000);
        const conn = await JsonLineConnection.open(this.adapter, TERMINAL_PORT);
        conn.send({ type: "open", rows, cols, cwd });
        return conn;
    }

    /** Connect to the Reynard GUI relay. Returns a JsonLineConnection of {event, data} messages. */
    async reynard() {
        await this.waitForPort(REYNARD_RELAY_PORT, 300000);
        return JsonLineConnection.open(this.adapter, REYNARD_RELAY_PORT);
    }

    /** Connect to the UR5e simulation relay (UR5e snapshot only). Returns a JsonLineConnection. */
    async ur5e() {
        await this.waitForPort(UR5E_RELAY_PORT, 300000);
        return JsonLineConnection.open(this.adapter, UR5E_RELAY_PORT);
    }

    /** Send a shell command to the guest serial console (debugging) */
    serialSend(text) {
        if (this.worker) this.worker.postMessage({ cmd: "serial", text });
        else this.emulator.serial0_send(text);
    }

    async saveState() {
        if (!this.emulator) throw new Error("saveState is only available in main thread mode");
        return this.emulator.save_state();
    }

    destroy() {
        if (this.emulator) {
            this.emulator.destroy();
            this.emulator = null;
        }
        if (this.worker) {
            this.worker.postMessage({ cmd: "destroy" });
            this.worker = null;
        }
        this._kernel = null;
    }
}

/**
 * Make bc.close() also stop a relay: no reconnects to the guest and nothing more posted to the channel (the demo page
 * closes the relay when it restarts or replaces the virtual machine).
 */
function stoppableRelay(bc, getConn) {
    const state = { stopped: false };
    const closeChannel = bc.close.bind(bc);
    bc.close = () => {
        state.stopped = true;
        const conn = getConn();
        if (conn && !conn.closed) conn.close();
        closeChannel();
    };
    return state;
}

/**
 * Relay Reynard GUI events between the guest and any number of GUI views using a BroadcastChannel,
 * so the GUI can live in an iframe, a JupyterLab panel or a separate browser tab of the same site.
 */
export const REYNARD_CHANNEL = "rrsandbox-reynard";

export async function startReynardBroadcastRelay(sandbox) {
    const bc = new BroadcastChannel(REYNARD_CHANNEL);
    let conn = null;
    let last = {};
    const relay = stoppableRelay(bc, () => conn);
    const connect = async () => {
        if (relay.stopped) return;
        conn = await sandbox.reynard();
        if (relay.stopped) { conn.close(); return; }
        conn.onMessage((msg) => {
            if (relay.stopped) return;
            // Remember the latest state so newly opened views can be initialized
            if (msg.event === "update" || msg.event === "color") last[msg.event] = msg;
            if (msg.event === "teleport") last.update = { event: "update", data: { ...(last.update?.data || {}), ...msg.data } };
            if (msg.event === "arm") last.update = { event: "update", data: { ...(last.update?.data || {}), ...msg.data } };
            bc.postMessage(msg);
        });
        conn.onClose(() => {
            if (!relay.stopped) setTimeout(connect, 1000);
        });
    };
    bc.onmessage = (ev) => {
        const msg = ev.data;
        if (!msg) return;
        if (msg.event === "hello") {
            for (const m of Object.values(last)) bc.postMessage(m);
            bc.postMessage({ event: "sandbox_ready", data: true });
            return;
        }
        if (msg.event === "new_message" && conn && !conn.closed) {
            conn.send(msg);
        }
    };
    await connect();
    bc.postMessage({ event: "sandbox_ready", data: true });
    return bc;
}

/**
 * Relay the UR5e simulation (guest/ur5e_sandbox.py) to UR5e panels (web/ur5e/) over a BroadcastChannel. Panels draw
 * the cell, render camera images on request and send jog/gripper commands. Camera requests are answered with an
 * error right away when no panel has been seen recently, instead of letting the guest time out.
 */
export const UR5E_CHANNEL = "rrsandbox-ur5e";

export async function startUr5eBroadcastRelay(sandbox) {
    const bc = new BroadcastChannel(UR5E_CHANNEL);
    let conn = null;
    const last = {};
    let panelSeen = 0;
    const panelAlive = () => performance.now() - panelSeen < 6000;
    const relay = stoppableRelay(bc, () => conn);
    const connect = async () => {
        if (relay.stopped) return;
        conn = await sandbox.ur5e();
        if (relay.stopped) { conn.close(); return; }
        conn.onMessage((msg) => {
            if (relay.stopped) return;
            if (msg.event === "state" || msg.event === "blocks") last[msg.event] = msg;
            if (msg.event === "capture" && !panelAlive()) {
                conn.send({ event: "frame_error", data: { id: msg.data.id,
                    error: "the 3D view of the UR5e page is not open (it renders the camera images)" } });
                return;
            }
            bc.postMessage(msg);
        });
        conn.onClose(() => {
            if (!relay.stopped) setTimeout(() => connect().catch((e) => console.error("rrsandbox: UR5e relay", e)), 1000);
        });
        conn.send({ event: "hello" });
    };
    bc.onmessage = (ev) => {
        const msg = ev.data;
        if (!msg) return;
        panelSeen = performance.now();
        if (msg.event === "panel_alive") return;
        if (msg.event === "hello") {
            for (const m of Object.values(last)) bc.postMessage(m);
            bc.postMessage({ event: "sandbox_ready", data: true });
        }
        if (conn && !conn.closed) conn.send(msg);
    };
    await connect();
    bc.postMessage({ event: "sandbox_ready", data: true });
    return bc;
}
