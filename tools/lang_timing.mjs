#!/usr/bin/env node
// Restore the Reynard snapshot under node and time commands in the guest (debugging start-up times).
// Usage: node tools/lang_timing.mjs <web dir> '<shell command>' ...
import path from "node:path";
import fs from "node:fs";
import { KernelClient } from "../web/rrsandbox/bridge.js";
const WEB = path.resolve(process.argv[2] || "build/web");
const COMMANDS = process.argv.slice(3);
const { V86 } = await import(path.join(WEB, "v86/libv86.mjs"));
const zst = process.env.STATE || path.join(WEB, "images/rrsandbox-state.bin");  // decompressed snapshot
const emulator = new V86({
    wasm_path: path.join(WEB, "v86/v86.wasm"),
    bios: { url: path.join(WEB, "bios/seabios.bin") },
    vga_bios: { url: path.join(WEB, "bios/vgabios.bin") },
    autostart: true,
    memory_size: 512 * 1024 * 1024,
    vga_memory_size: 2 * 1024 * 1024,
    net_device: { type: "virtio", relay_url: "fetch" },
    initial_state: { buffer: fs.readFileSync(zst).buffer },
    preserve_mac_from_state_image: true,
    filesystem: {
        baseurl: path.join(WEB, "images/rrsandbox-rootfs-flat"),
        basefs: path.join(WEB, "images/rrsandbox-fs.json"),
    },
});
await new Promise((r) => emulator.add_listener("emulator-ready", r));
await new Promise((r) => setTimeout(r, 2000));
// PUT="host:guest,..." copies host files into the guest filesystem first
for (const pair of (process.env.PUT || "").split(",").filter(Boolean)) {
    const [src, dst] = pair.split(":");
    await emulator.create_file(dst, new Uint8Array(fs.readFileSync(src)));
}
const kernel = await KernelClient.connect(emulator.network_adapter);
for (const cmd of COMMANDS) {
    const code = `import subprocess, time\nt = time.time()\nr = subprocess.run(${JSON.stringify(cmd)}, shell=True, capture_output=True, text=True)\nprint(f"{time.time() - t:6.1f} s  rc={r.returncode}  ${cmd.replace(/[{}"\\]/g, "")}")\nprint((r.stdout + r.stderr)[-600:])`;
    await kernel.execute(code, (m) => { if (m.type === "stream") process.stdout.write(m.text); }, true);
}
emulator.destroy();
process.exit(0);
