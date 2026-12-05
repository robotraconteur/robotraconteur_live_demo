// Reynard the Robot with Robot Raconteur in TypeScript
// ====================================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// This TypeScript program runs with Node.js inside a small Linux virtual machine in your browser.
// Nothing is installed on your computer and no server runs your code.
// Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
//
// This demo uses software emulation and is not reflective of real world
// Robot Raconteur performance.
//
// The Reynard the Robot simulation and its Robot Raconteur service also run
// inside the virtual machine. The panel on the right shows the robot.
// The TypeScript client is asynchronous: every request returns a Promise, so use "await".

import { RobotRaconteurNode } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const sleep = (seconds: number) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));
const deg = (rad: number) => (rad * 180) / Math.PI;
const rad = (deg: number) => (deg * Math.PI) / 180;

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));

// Connect to Reynard. Robot Raconteur uses URLs to find services.
const c = await node.connectService("rr+tcp://localhost:29200?service=reynard");

// Say something. Look for the message in the Reynard panel.
await c.callFunction("say", ["Hello from TypeScript in the browser!"]);

// Move the robot. Positions are in meters.
await c.callFunction("teleport", [0.1, -0.2]);
await sleep(0.5);
const pos: Float64Array = await c.getProperty("robot_position");
console.log(`Robot position: (${pos[0].toFixed(3)}, ${pos[1].toFixed(3)})`);

// Move the arm. Joint angles are in radians.
await c.callFunction("setf_arm_position", [rad(100), rad(-30), rad(-70)]);
await sleep(0.5);
const arm: Float64Array = await c.callFunction("getf_arm_position", []);
console.log("Arm angles (degrees):", Array.from(arm, (a) => deg(a).toFixed(1)).join(" "));

// Read the latest robot state streamed over a "wire".
let state = (await c.peekWireInValue("state")).value;
console.log(`State: position (${state.robot_position[0].toFixed(3)}, ${state.robot_position[1].toFixed(3)})`);

// Drive the robot with a velocity command and watch the state change.
// drive_robot(vel_x, vel_y, timeout, wait): with wait=false it returns immediately.
await c.callFunction("drive_robot", [0.05, 0.0, 2.0, false]);
for (let i = 0; i < 5; i++) {
    state = (await c.peekWireInValue("state")).value;
    console.log(`t=${state.time.toFixed(2)} x=${state.robot_position[0].toFixed(3)}`);
    await sleep(0.5);
}

// Change Reynard's color (red, green, blue between 0 and 1).
await c.setProperty("color", [0.2, 0.5, 0.9]);

await node.shutdown();
console.log("Done! Try the other examples in the file menu at the top.");
