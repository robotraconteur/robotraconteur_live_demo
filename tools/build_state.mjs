#!/usr/bin/env node
// Boot the sandbox guest in v86 under node, wait until the kernel runner and the Reynard service are up,
// warm up Python imports and a Robot Raconteur connection, then save the emulator state so the browser can
// restore a running system instead of booting Linux.
//
// Usage: node tools/build_state.mjs <web dir> [memory MB] [profile]
//   profile "reynard" (default): images/rrsandbox-state.bin, the Reynard page
//   profile "ur5e": images/rrsandbox-ur5e-state.bin, the UR5e page. The guest boots as usual (Reynard), then this
//   script stops Reynard and starts the UR5e work cell (guest/ur5e_sandbox.py) before warming up.

import path from "node:path";
import fs from "node:fs";
import { JsonLineConnection, KernelClient } from "../web/rrsandbox/bridge.js";

const WEB = path.resolve(process.argv[2] || "build/web");
const MEMORY_MB = parseInt(process.argv[3] || "512");
const PROFILE = process.argv[4] || "reynard";
if (!["reynard", "ur5e"].includes(PROFILE)) throw new Error(`unknown profile ${PROFILE}`);
const OUTPUT_FILE = path.join(WEB, PROFILE === "ur5e" ? "images/rrsandbox-ur5e-state.bin" : "images/rrsandbox-state.bin");
// A small JPEG for camera requests (the browser renders the real images)
const DUMMY_JPEG = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHBYWICwgIyYnKSopGR8tMC0oMCUoKSj/2wBDAQcHBwoIChMKChMoGhYaKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCj/wAARCAAYACADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD0miiivKO4KKKKACiiigAooooA/9k=";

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

let ur5eRelay = null;
if (PROFILE === "ur5e") {
    emulator.serial0_send("rc-service reynard-sandbox stop; rc-service ur5e-sandbox start\n");
    // Show the service log on the console while it starts (diagnostics)
    const logTimer = setInterval(() => {
        emulator.serial0_send("tail -n 5 /var/log/ur5e-sandbox.log; rc-service ur5e-sandbox status\n");
        log("ur5e console:\n" + serial.slice(-1500));
    }, 60000);
    for (const port of [29220, 52511, 52521, 59823]) {
        await waitPort(port, 30 * 60 * 1000);
        log(`ur5e port ${port} open`);
    }
    clearInterval(logTimer);
    // Play the browser: answer camera requests
    ur5eRelay = await JsonLineConnection.open(emulator.network_adapter, 29220);
    ur5eRelay.onMessage((m) => {
        if (m.event === "capture") ur5eRelay.send({ event: "frame", data: { id: m.data.id, jpeg: DUMMY_JPEG } });
    });
    ur5eRelay.send({ event: "hello" });
}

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
if (PROFILE === "reynard") {
    await run("_c = RRN.ConnectService('rr+tcp://localhost:29200?service=reynard')\nprint(_c.robot_position)\n" +
              "RRN.DisconnectService(_c)\ndel _c");
} else {
    // The UR5e examples: standard types, companion utilities, kinematics, the camera
    await run(`
from RobotRaconteurCompanion.Util.GeometryUtil import GeometryUtil
from RobotRaconteurCompanion.Util.ImageUtil import ImageUtil
from RobotRaconteurCompanion.Util.RobotUtil import RobotUtil
from IPython.display import display, Image as ShowImage
from PIL import Image
import general_robotics_toolbox as rox
from general_robotics_toolbox.general_robotics_toolbox_invkin import ur_invkin
import numpy as np, io, time
_r = RRN.ConnectService('rr+tcp://localhost:52511?service=robot')
_g = RRN.ConnectService('rr+tcp://localhost:52521?service=gripper')
_cam = RRN.ConnectService('rr+tcp://localhost:59823?service=camera')
_mode = RRN.GetConstants("com.robotraconteur.robotics.robot", _r)["RobotCommandMode"]
_rox = RobotUtil(client_obj=_r).robot_info_to_rox_robot(_r.robot_info, 0)
_geom = GeometryUtil(client_obj=_r)
_q = _r.robot_state.PeekInValue()[0].joint_position
_T = rox.fwdkin(_rox, _q)
print(_r.robot_state.PeekInValue()[0].kin_chain_tcp[0]["position"])
print(len(ur_invkin(_rox, _T, _q)), "IK solutions")
_r.command_mode = _mode["halt"]
_r.command_mode = _mode["jog"]
_r.jog_freespace(_q + 0.05, np.ones(6), True)
_r.jog_freespace(_q, np.ones(6), True)
_r.command_mode = _mode["halt"]
_r.command_mode = _mode["trajectory"]
_JTW = RRN.GetStructureType("com.robotraconteur.robotics.trajectory.JointTrajectoryWaypoint", _r)
_JT = RRN.GetStructureType("com.robotraconteur.robotics.trajectory.JointTrajectory", _r)
_wps = []
for _i in range(5):
    _wp = _JTW(); _wp.joint_position = _q + 0.01 * _i; _wp.time_from_start = 0.05 * _i; _wps.append(_wp)
_traj = _JT(); _traj.joint_names = [j.joint_identifier.name for j in _r.robot_info.joint_info]; _traj.waypoints = _wps
_gen = _r.execute_trajectory(_traj)
while _gen.TryNext()[0]: pass
_r.command_mode = _mode["halt"]
print(_g.tool_state.PeekInValue()[0].tool_state_flags)
_img = ImageUtil(client_obj=_cam).image_to_array(_cam.capture_frame())
print(_img.shape)
print(len(_cam.capture_frame_compressed().data))
_b = io.BytesIO(); Image.fromarray(np.ascontiguousarray(_img[:, :, ::-1])).save(_b, "JPEG"); display(ShowImage(data=_b.getvalue(), format="jpeg"))
for _o in (_r, _g, _cam): RRN.DisconnectService(_o)
del _r, _g, _cam, _o
`);
}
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
if (ur5eRelay) {
    // Start the page from a clean cell: robot at home, blocks in place
    ur5eRelay.send({ event: "reset_scene" });
    await new Promise((r) => setTimeout(r, 3000));
    ur5eRelay.close();
}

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
