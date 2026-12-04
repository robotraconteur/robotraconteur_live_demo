#!/usr/bin/env node
// Debug the v86 fetch network adapter: boot, start a TCP listener in the guest, probe/connect from JS.
import path from "node:path";
const WEB = path.resolve(process.argv[2] || "build/web");
const { V86 } = await import(path.join(WEB, "v86/libv86.mjs"));
const t0 = Date.now();
const log = (s) => console.log(`\n[${((Date.now() - t0) / 1000).toFixed(1)}s] ${s}`);
const emulator = new V86({
    wasm_path: path.join(WEB, "v86/v86.wasm"),
    bios: { url: path.join(WEB, "bios/seabios.bin") },
    vga_bios: { url: path.join(WEB, "bios/vgabios.bin") },
    autostart: true,
    memory_size: 512 * 1024 * 1024,
    vga_memory_size: 2 * 1024 * 1024,
    net_device: { type: "virtio", relay_url: "fetch" },
    bzimage_initrd_from_filesystem: true,
    cmdline: "rw root=host9p rootfstype=9p rootflags=trans=virtio,cache=none modules=virtio_pci tsc=reliable console=ttyS0" + (process.env.FULL ? "" : " init=/bin/sh"),
    filesystem: {
        baseurl: path.join(WEB, "images/rrsandbox-rootfs-flat"),
        basefs: path.join(WEB, "images/rrsandbox-fs.json"),
    },
});
let out = "", stage = 0;
emulator.add_listener("serial0-output-byte", (b) => { const c = String.fromCharCode(b); process.stdout.write(c); out += c; });
emulator.add_listener("net0-send", (d) => console.log(`\n[net0-send ${d.length} bytes]`));
const adapter = () => emulator.network_adapter;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
while (!out.includes("~ #") && !out.includes("/ #") && !out.includes("localhost:~# ")) await wait(1000);
log("shell");
if (process.env.FULL) emulator.serial0_send("cat /sys/class/net/eth0/address; ip addr show eth0; (nc -lk -p 1234 -e echo hello &); sleep 2; ping -c 2 192.168.86.1\n"); else emulator.serial0_send("mount -t proc proc /proc; mount -t sysfs sys /sys; modprobe virtio_net; ip link set lo up; ip link set eth0 up; ip addr add 192.168.86.100/24 dev eth0; ip addr; (nc -lk -p 1234 -e echo hello &) ; sleep 2; ping -c 2 192.168.86.1\n");
await wait(30000);
log("vm_mac " + Array.from(adapter().vm_mac).map((x) => x.toString(16)).join(":"));
const r = await Promise.race([adapter().tcp_probe(1234), wait(5000).then(() => "timeout")]);
log("probe 1234: " + r);
const r2 = await Promise.race([adapter().tcp_probe(4321), wait(5000).then(() => "timeout")]);
log("probe 4321 (closed): " + r2);
emulator.destroy();
process.exit(0);
