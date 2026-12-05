// UR5e robot with the Robot Raconteur standard types, in TypeScript
// =================================================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// This TypeScript program runs with Node.js inside a small Linux virtual machine in your browser.
// Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
//
// A simulated UR5e robot, a vacuum gripper and an overhead camera run in the same
// virtual machine. Their drivers use the Robot Raconteur *standard types*
// (com.robotraconteur.robotics.robot.Robot, ...), so this program would work
// the same way with a real robot that has a Robot Raconteur driver: only the URL
// changes. The panel on the right shows the robot.
// The TypeScript client is asynchronous: every request returns a Promise, so use "await".
//
// This demo uses software emulation and is not reflective of real world
// Robot Raconteur performance.

import { RobotRaconteurNode, getConstants } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const deg = (rad: number) => (rad * 180) / Math.PI;
const rad = (deg: number) => (deg * Math.PI) / 180;
const degrees = (q: ArrayLike<number>) => "[" + Array.from(q, (v) => deg(v).toFixed(0)).join(" ") + "]";

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));

// Connect to the robot driver
const c = await node.connectService("rr+tcp://localhost:52511?service=robot");

// robot_info describes the robot: device information, joints and kinematics
const info: any = await c.getProperty("robot_info");
console.log(`Robot: ${info.device_info.model.name} - ${info.device_info.user_description}`);
for (const j of info.joint_info) {
    const lim = j.joint_limits;
    console.log(`  ${j.joint_identifier.name.padEnd(20)} ${deg(lim.lower).toFixed(1).padStart(7)} to ` +
        `${deg(lim.upper).toFixed(1).padStart(6)} deg, max ${lim.velocity.toFixed(2)} rad/s`);
}

// Enum constants such as RobotCommandMode come from the service definition
const robotConst = getConstants(c, "com.robotraconteur.robotics.robot");
const mode = robotConst.RobotCommandMode;
const flags = robotConst.RobotStateFlags;

// robot_state is a "wire": the driver streams the latest state.
// peekWireInValue() returns { value, timestamp }
let state: any = (await c.peekWireInValue("robot_state")).value;
console.log(`Command mode: ${state.command_mode} (halt = ${mode.halt})`);
console.log("Joint angles (deg):", degrees(state.joint_position));
// 64-bit integers are BigInts in JavaScript
console.log("Enabled:", (state.robot_state_flags & BigInt(flags.enabled)) !== 0n);

// To move, select a command mode. Always switch to "halt" first.
await c.setProperty("command_mode", mode.halt);
await c.setProperty("command_mode", mode.jog);

// jog_freespace moves to joint angles (radians) with a maximum joint speed.
// The last argument (wait = true) returns when the move is finished.
const ones = [1, 1, 1, 1, 1, 1];
await c.callFunction("jog_freespace", [[30, -75, 70, -90, -90, 0].map(rad), ones, true]);
await c.callFunction("jog_freespace", [[-30, -90, 90, -60, -90, 90].map(rad), ones, true]);
await c.callFunction("jog_freespace", [[0, -90, 90, -90, -90, 0].map(rad), ones, true]);  // home

// The state also has the pose of the robot flange (tool0) relative to the
// robot base: one com.robotraconteur.geometry.Pose per kinematic chain, with
// a position (x, y, z in meters) and an orientation quaternion (w, x, y, z).
state = (await c.peekWireInValue("robot_state")).value;
const { position: p, orientation: q } = state.kin_chain_tcp[0];
console.log(`Flange position (m): x=${p.x.toFixed(3)} y=${p.y.toFixed(3)} z=${p.z.toFixed(3)}`);
console.log(`Flange orientation: w=${q.w.toFixed(3)} x=${q.x.toFixed(3)} y=${q.y.toFixed(3)} z=${q.z.toFixed(3)}`);

// Back to halt
await c.setProperty("command_mode", mode.halt);
await node.shutdown();
console.log("Done! Try the other examples in the file menu at the top.");
