// Jog the UR5e (jog_freespace and jog_joint)
// ==========================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// "jog" mode is for interactive motion: each call starts a new move, and a new
// call replaces the previous one. The jog buttons in the panel use jog_joint.

import { RobotRaconteurNode, getConstants } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const sleep = (seconds: number) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));
const deg = (rad: number) => (rad * 180) / Math.PI;
const now = () => performance.now() / 1000;

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));
const c = await node.connectService("rr+tcp://localhost:52511?service=robot");
const mode = getConstants(c, "com.robotraconteur.robotics.robot").RobotCommandMode;

await c.setProperty("command_mode", mode.halt);
await c.setProperty("command_mode", mode.jog);

const start: Float64Array = ((await c.peekWireInValue("robot_state")).value as any).joint_position;
const ones = [1, 1, 1, 1, 1, 1];

// Follow a sine wave on the base joint for 8 seconds, without waiting for each move
const t0 = now();
while (now() - t0 < 8) {
    const t = now() - t0;
    const target = Array.from(start);
    target[0] = start[0] + 0.4 * Math.sin((2 * Math.PI * t) / 4);
    await c.callFunction("jog_freespace", [target, ones, false]);
    const q = ((await c.peekWireInValue("robot_state")).value as any).joint_position;
    console.log(`t=${t.toFixed(1).padStart(4)} s  base joint ${deg(q[0]).toFixed(1).padStart(6)} deg`);
    await sleep(0.25);
}

// jog_joint drives joints at a velocity (rad/s) for a time (s)
await c.callFunction("jog_joint", [[0, 0, 0, 0, 0, 0.8], 1.5, true]);
await c.callFunction("jog_joint", [[0, 0, 0, 0, 0, -0.8], 1.5, true]);

// Return to the start
await c.callFunction("jog_freespace", [start, ones, true]);
await c.setProperty("command_mode", mode.halt);
await node.shutdown();
console.log("Done");
