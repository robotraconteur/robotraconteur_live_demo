// Vacuum gripper (com.robotraconteur.robotics.tool.Tool)
// ======================================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// The gripper is a separate Robot Raconteur service: a standard "Tool".
// close() turns the suction on and open() turns it off. The suction cup picks
// a block when it touches the block's top face.
//
// The joint angles below put the suction cup above, on and next to the green
// block. They were computed with inverse kinematics (the Python version of this
// example shows how, with general_robotics_toolbox).

import { RobotRaconteurNode, getConstants } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const sleep = (seconds: number) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));
const rad = (deg: number) => (deg * Math.PI) / 180;

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));
const robot = await node.connectService("rr+tcp://localhost:52511?service=robot");
const gripper = await node.connectService("rr+tcp://localhost:52521?service=gripper");

const toolFlags = getConstants(gripper, "com.robotraconteur.robotics.tool").ToolStateFlags;
const mode = getConstants(robot, "com.robotraconteur.robotics.robot").RobotCommandMode;

const deviceInfo: any = await gripper.getProperty("device_info");
console.log("Gripper:", deviceInfo.user_description);
// tcp is the tool center point (the cup face) relative to the flange: a
// com.robotraconteur.geometry.Transform with a rotation and a translation
const tcp = ((await gripper.getProperty("tool_info")) as any).tcp.translation;
console.log(`TCP offset from the flange (m): ${tcp.x} ${tcp.y} ${tcp.z}`);

async function move(qDeg: number[], speed = 1) {
    await robot.callFunction("jog_freespace", [qDeg.map(rad), qDeg.map(() => speed), true]);
}

async function gripperState() {
    await sleep(0.3);  // the tool_state wire updates 10 times per second: wait for a fresh value
    const f = ((await gripper.peekWireInValue("tool_state")).value as any).tool_state_flags;
    return ["opened", "closed", "gripping", "missed"].filter((n) => (f & toolFlags[n]) !== 0).join(", ");
}

await robot.setProperty("command_mode", mode.halt);
await robot.setProperty("command_mode", mode.jog);

// The green block: 5 cm cube on the table at x=0.62, y=0.12 (robot base frame)
await move([-1.23, -66.38, 94.07, -117.70, -90, -91.23]);        // 10 cm above the block
await move([-1.23, -58.73, 99.51, -130.78, -90, -91.23], 0.5);   // touch the top face
await gripper.callFunction("close");                             // suction on
console.log("Gripper:", await gripperState());

await move([-1.23, -69.15, 90.08, -110.93, -90, -91.23]);        // lift
await move([-23.46, -92.93, 118.18, -115.26, -90, -113.46]);     // carry
await move([-23.46, -77.72, 129.51, -141.79, -90, -113.46], 0.5);
await gripper.callFunction("open");                              // suction off: the block drops
console.log("Gripper:", await gripperState());
await move([-23.46, -92.93, 118.18, -115.26, -90, -113.46]);

await robot.setProperty("command_mode", mode.halt);
await node.shutdown();
console.log("Done. Use 'Reset scene' in the panel to put the blocks back.");
