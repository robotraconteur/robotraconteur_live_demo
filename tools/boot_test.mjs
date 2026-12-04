#!/usr/bin/env node
// Boot the guest under node and print the serial console for a while (debugging).
// Usage: node tools/boot_test.mjs <web dir> <seconds> [extra kernel cmdline]
import path from "node:path";
const WEB = path.resolve(process.argv[2] || "build/web");
const SECONDS = parseInt(process.argv[3] || "120");
const CMDLINE = process.argv[4] || "rw root=host9p rootfstype=9p rootflags=trans=virtio,cache=none modules=virtio_pci tsc=reliable console=ttyS0";
const { V86 } = await import(path.join(WEB, "v86/libv86.mjs"));
const emulator = new V86({
    wasm_path: path.join(WEB, "v86/v86.wasm"),
    bios: { url: path.join(WEB, "bios/seabios.bin") },
    vga_bios: { url: path.join(WEB, "bios/vgabios.bin") },
    autostart: true,
    memory_size: 512 * 1024 * 1024,
    vga_memory_size: 2 * 1024 * 1024,
    net_device: { type: "virtio", relay_url: "fetch" },
    bzimage_initrd_from_filesystem: true,
    cmdline: CMDLINE,
    filesystem: {
        baseurl: path.join(WEB, "images/rrsandbox-rootfs-flat"),
        basefs: path.join(WEB, "images/rrsandbox-fs.json"),
    },
});
// Commands to run after the autologin prompt, from the COMMANDS environment variable
let out = "", sent = false;
emulator.add_listener("serial0-output-byte", (b) => {
    const c = String.fromCharCode(b);
    process.stdout.write(c);
    out += c;
    if (!sent && out.includes("localhost:~# ")) {
        sent = true;
        if (process.env.COMMANDS) emulator.serial0_send(process.env.COMMANDS + "\n");
    }
});
setTimeout(() => { emulator.destroy(); process.exit(0); }, SECONDS * 1000);
