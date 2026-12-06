// Stream joint commands (position_command wire)
// =============================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// In "position_command" mode the client streams a joint command for every
// update, like a real-time controller. Each command carries:
//   seqno        increasing command counter
//   state_seqno  seqno of the latest robot_state: the driver ignores stale
//                commands (a safety check if the client falls behind)
//
// The emulated computer is slow, so this loop runs at about 10 Hz instead of
// the usual 100 Hz or more.

import { RobotRaconteurNode, getConstants, newStructure } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const sleep = (seconds: number) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));
const degrees = (q: ArrayLike<number>) => "[" + Array.from(q, (v) => ((v * 180) / Math.PI).toFixed(0)).join(" ") + "]";
const now = () => performance.now() / 1000;

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));
const c = await node.connectService("rr+tcp://localhost:52511?service=robot");
const mode = getConstants(c, "com.robotraconteur.robotics.robot").RobotCommandMode;

await c.setProperty("command_mode", mode.halt);
await c.setProperty("command_mode", mode.position_command);

// Connect the wires: commands out, state in
const cmdW = await c.connectWire("position_command");
const stateW = await c.connectWire("robot_state");
await c.waitWireInValueValid(stateW, 5000);

let seqno = 1;
const q0: Float64Array = (c.getWireInValue(stateW).value as any).joint_position;
const t0 = now();
while (now() - t0 < 8) {
    const t = now() - t0;
    const state: any = c.getWireInValue(stateW).value;
    seqno++;
    const cmd = newStructure(c, "com.robotraconteur.robotics.robot.RobotJointCommand");
    cmd.seqno = BigInt(seqno);           // uint64: a BigInt
    cmd.state_seqno = state.seqno;
    // Circle-ish motion with the shoulder and elbow
    const q = Array.from(q0);
    q[0] += 0.3 * Math.sin(t);
    q[1] += 0.2 * Math.sin(t);
    q[2] += 0.2 * Math.cos(t) - 0.2;
    cmd.command = q;
    c.setWireOutValue(cmdW, cmd);
    if (seqno % 10 === 0) {
        console.log(`t=${t.toFixed(1).padStart(4)} s  commanded ${degrees(q.slice(0, 3))}  ` +
            `actual ${degrees(state.joint_position.slice(0, 3))}`);
    }
    await sleep(0.1);
}

await c.closeWire(cmdW);
await c.closeWire(stateW);
await c.setProperty("command_mode", mode.halt);
await node.shutdown();
console.log("Done");
