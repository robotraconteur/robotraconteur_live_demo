// Runs the v86 emulator in a Web Worker so the emulated CPU does not block the page's main thread.
// The page talks to it with postMessage; see WorkerNetworkAdapter in bridge.js.
//
// page -> worker: {cmd: "start", libUrl, config}
//                 {cmd: "connect", id, port} | {cmd: "write", id, data} | {cmd: "close", id}
//                 {cmd: "probe", id, port} | {cmd: "serial", text} | {cmd: "destroy"}
// worker -> page: {ev: "ready"} | {ev: "error", message} | {ev: "serial", text}
//                 {ev: "conn", id, type: "connect"|"data"|"close"|"shutdown", data}
//                 {ev: "probe", id, result}

let emulator = null;
const conns = new Map();

self.onmessage = async (e) => {
    const m = e.data;
    try {
        switch (m.cmd) {
            case "start": {
                const { V86 } = await import(m.libUrl);
                emulator = new V86(m.config);
                if (m.serial) {
                    let buf = "";
                    let timer = null;
                    emulator.add_listener("serial0-output-byte", (b) => {
                        buf += String.fromCharCode(b);
                        if (!timer) {
                            timer = setTimeout(() => {
                                self.postMessage({ ev: "serial", text: buf });
                                buf = "";
                                timer = null;
                            }, 50);
                        }
                    });
                }
                emulator.add_listener("emulator-ready", () => self.postMessage({ ev: "ready" }));
                break;
            }
            case "connect": {
                const conn = emulator.network_adapter.connect(m.port);
                conns.set(m.id, conn);
                for (const type of ["connect", "close", "shutdown"]) {
                    conn.on(type, () => {
                        self.postMessage({ ev: "conn", id: m.id, type });
                        if (type !== "connect") conns.delete(m.id);
                    });
                }
                conn.on("data", (data) => {
                    const copy = new Uint8Array(data);
                    self.postMessage({ ev: "conn", id: m.id, type: "data", data: copy }, [copy.buffer]);
                });
                break;
            }
            case "write": {
                const conn = conns.get(m.id);
                if (conn) conn.write(m.data);
                break;
            }
            case "close": {
                const conn = conns.get(m.id);
                if (conn) conn.close();
                conns.delete(m.id);
                break;
            }
            case "probe": {
                const result = await emulator.network_adapter.tcp_probe(m.port);
                self.postMessage({ ev: "probe", id: m.id, result });
                break;
            }
            case "serial":
                emulator.serial0_send(m.text);
                break;
            case "destroy":
                if (emulator) emulator.destroy();
                emulator = null;
                self.close();
                break;
        }
    } catch (err) {
        self.postMessage({ ev: "error", message: String(err && err.stack || err) });
    }
};
