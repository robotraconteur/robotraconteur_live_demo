#!/usr/bin/env node
// Boot the sandbox guest in v86 under node, wait until the kernel runner and the Reynard service are up,
// warm up Python imports and a Robot Raconteur connection, then save the emulator state so the browser can
// restore a running system instead of booting Linux.
//
// Usage: node tools/build_state.mjs <web dir> [memory MB]

import path from "node:path";
import fs from "node:fs";
import { JsonLineConnection, KernelClient } from "../web/rrsandbox/bridge.js";

const WEB = path.resolve(process.argv[2] || "build/web");
const MEMORY_MB = parseInt(process.argv[3] || "512");
const OUTPUT_FILE = path.join(WEB, "images/rrsandbox-state.bin");

const { V86 } = await import(path.join(WEB, "v86/libv86.mjs"));

const t0 = Date.now();
const log = (s) => console.log(`[${((Date.now() - t0) / 1000).toFixed(1)}s] ${s}`);

const emulator = new V86({
    wasm_path: path.join(WEB, "v86/v86.wasm"),
    bios: { url: path.join(WEB, "bios/seabios.bin") },
    vga_bios: { url: path.join(WEB, "bios/vgabios.bin") },
    autostart: true,
    memory_size: MEMORY_MB * 1024 * 1024,
    vga_memory_size: 2 * 1024 * 1024,
    net_device: { type: "virtio", relay_url: "fetch" },
    bzimage_initrd_from_filesystem: true,
    cmdline: "rw root=host9p rootfstype=9p rootflags=trans=virtio,cache=none modules=virtio_pci tsc=reliable console=ttyS0",
    filesystem: {
        baseurl: path.join(WEB, "images/rrsandbox-rootfs-flat"),
        basefs: path.join(WEB, "images/rrsandbox-fs.json"),
    },
});

let serial = "", loggedIn = false;
emulator.add_listener("serial0-output-byte", (b) => {
    const c = String.fromCharCode(b);
    serial += c;
    if (process.env.SHOW_SERIAL) process.stdout.write(c);
    if (!loggedIn && serial.includes("localhost:~# ")) {
        loggedIn = true;
        log("login prompt reached");
        // Show service status in the console log (diagnostics if the ports never open)
        emulator.serial0_send("ip addr show eth0 | grep inet; netstat -ltn\n");
    }
});

await new Promise((r) => emulator.add_listener("emulator-ready", r));
log("emulator ready, booting");

async function waitPort(port, timeoutMs) {
    const t = Date.now();
    while (Date.now() - t < timeoutMs) {
        const open = await Promise.race([
            emulator.network_adapter.tcp_probe(port),
            new Promise((r) => setTimeout(() => r("timeout"), 30000)),
        ]);
        if (open === true) return;
        if (process.env.DEBUG_PROBE) log(`probe ${port}: ${open}`);
        await new Promise((r) => setTimeout(r, 2000));
    }
    console.log(serial.slice(-4000));
    throw new Error(`port ${port} did not open`);
}

// Probing before the guest's virtio-net driver is initialized crashes v86 (RangeError in write_blob)
while (!loggedIn) await new Promise((r) => setTimeout(r, 1000));
await waitPort(9100, 30 * 60 * 1000);
log("kernel runner port open");
await waitPort(29210, 30 * 60 * 1000);
log("reynard relay port open");
await waitPort(9101, 30 * 60 * 1000);
log("terminal server port open");

const kernel = await KernelClient.connect(emulator.network_adapter);
log(`kernel hello: python ${kernel.hello.python.split(" ")[0]}, ipython ${kernel.hello.ipython}`);

async function run(code, expectError = false) {
    const t = Date.now();
    let out = "";
    const reply = await kernel.execute(code, (m) => {
        if (m.type === "stream") out += m.text;
        if (m.type === "error") out += m.traceback.join("\n");
        if (m.type === "execute_result") out += m.data["text/plain"] + "\n";
    }, true);
    log(`ran (${((Date.now() - t) / 1000).toFixed(1)}s, ${reply.status}): ${code.split("\n")[0]}\n${out}`);
    if ((reply.status !== "ok") !== expectError) throw new Error("warmup failed");
}

// Warm up: import everything a tutorial uses and make one connection, so the pages are cached in the guest
await run("import numpy, RobotRaconteur\nfrom RobotRaconteur.Client import *\nimport matplotlib.pyplot");
await run("_c = RRN.ConnectService('rr+tcp://localhost:29200?service=reynard')\nprint(_c.robot_position)\n" +
          "RRN.DisconnectService(_c)\ndel _c");
// The first traceback of a session imports and initializes IPython's traceback formatting (pygments,
// stack_data), which takes ~20 s on the emulated CPU. Do it now so errors and interrupts are fast for users.
await run("1/0", true);
await run("raise KeyboardInterrupt", true);
// numpy.linalg (OpenBLAS) must work on the emulated CPU
await run("import numpy as np\nnp.linalg.svd(np.random.rand(20, 20))\nprint(np.linalg.inv(np.eye(2) * 2))");
// First matplotlib figure (Agg rendering, PNG encoding, fonts)
await run("import matplotlib.pyplot as plt\nplt.plot([0, 1], [0, 1])\nplt.title('warmup')\nplt.show()");
// First plotly figure (figure validation; the browser draws it)
await run("import plotly.graph_objects as go\nfig = go.Figure(go.Scatter(x=[0, 1], y=[0, 1]))\nfig.show()");
await run("import time\nt = time.perf_counter()\ntry:\n    1/0\nexcept Exception:\n    pass\nprint('ok')");
kernel.close();

// Warm up a terminal session (bash and its startup files)
{
    const term = await JsonLineConnection.open(emulator.network_adapter, 9101);
    let text = "", exited = false;
    term.onMessage((m) => {
        if (m.type === "stdout") text += m.data;
        if (m.type === "exit") exited = true;
    });
    term.send({ type: "open", rows: 24, cols: 80 });
    term.send({ type: "stdin", data: "ls /opt/rrsandbox; python3 --version; exit\r" });
    const t0 = Date.now();
    while (!exited && Date.now() - t0 < 120000) await new Promise((r) => setTimeout(r, 200));
    log(`terminal warmup (${((Date.now() - t0) / 1000).toFixed(1)}s, exited=${exited}):\n${text}`);
    if (!exited || !text.includes("Python 3")) throw new Error("terminal warmup failed");
    term.close();
}

// Give the guest a moment to settle (close sockets) before the snapshot
await new Promise((r) => setTimeout(r, 5000));
emulator.serial0_send("sync\n");
await new Promise((r) => setTimeout(r, 3000));

const s = await emulator.save_state();
fs.writeFileSync(OUTPUT_FILE, new Uint8Array(s));
log(`saved ${OUTPUT_FILE} (${(s.byteLength / 1048576).toFixed(1)} MiB)`);
emulator.destroy();
process.exit(0);
