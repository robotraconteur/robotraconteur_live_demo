// Joint trajectories (execute_trajectory)
// =======================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// In "trajectory" mode the driver follows a JointTrajectory: a list of
// waypoints with joint positions and times. execute_trajectory returns a
// *generator*: loop over it with "for await" to follow the progress until the
// motion is done. Trajectories sent while one is running are queued.

import { RobotRaconteurNode, getConstants, newStructure } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const rad = (deg: number) => (deg * Math.PI) / 180;
const now = () => performance.now() / 1000;

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));
const c = await node.connectService("rr+tcp://localhost:52511?service=robot");
const info: any = await c.getProperty("robot_info");
const jointNames = info.joint_info.map((j: any) => j.joint_identifier.name);
const mode = getConstants(c, "com.robotraconteur.robotics.robot").RobotCommandMode;

await c.setProperty("command_mode", mode.halt);
await c.setProperty("command_mode", mode.trajectory);

// Waypoints every 50 ms between the given points (waypoints must be under 100 ms apart).
// newStructure() makes a structure with every field at its default value.
function makeTrajectory(jointPositions: ArrayLike<number>[], times: number[]) {
    const waypoints = [];
    const add = (q: number[], t: number) => {
        const wp = newStructure(c, "com.robotraconteur.robotics.trajectory.JointTrajectoryWaypoint");
        wp.joint_position = q;
        wp.time_from_start = t;
        waypoints.push(wp);
    };
    for (let i = 0; i < times.length - 1; i++) {
        const n = Math.max(1, Math.ceil((times[i + 1] - times[i]) / 0.05));
        for (let k = 0; k < n; k++) {
            const s = k / n;
            add(Array.from(jointPositions[i], (a, j) => (1 - s) * a + s * jointPositions[i + 1][j]),
                times[i] + s * (times[i + 1] - times[i]));
        }
    }
    add(Array.from(jointPositions[jointPositions.length - 1]), times[times.length - 1]);
    const traj = newStructure(c, "com.robotraconteur.robotics.trajectory.JointTrajectory");
    traj.joint_names = jointNames;
    traj.waypoints = waypoints;
    return traj;
}

const qStart: Float64Array = ((await c.peekWireInValue("robot_state")).value as any).joint_position;
const qA = [40, -70, 100, -120, -90, 0].map(rad);
const qB = [-40, -110, 120, -100, -90, 45].map(rad);

const traj = makeTrajectory([qStart, qA, qB, qStart], [0, 2, 4, 6]);
const count = (traj.waypoints as unknown[]).length;
console.log(`Trajectory with ${count} waypoints`);

await c.setProperty("speed_ratio", 1.0);
let t0 = now();
// The loop ends when the generator is closed: the trajectory is done
for await (const status of await c.callGenerator<any>("execute_trajectory", [traj])) {
    console.log(`${(now() - t0).toFixed(1).padStart(4)} s: trajectory time ${status.trajectory_time.toFixed(2)} s, ` +
        `waypoint ${status.current_waypoint} of ${count}`);
}

// speed_ratio scales the speed: 0.5 is half speed
await c.setProperty("speed_ratio", 2.0);
console.log("Again at double speed");
t0 = now();
for await (const _ of await c.callGenerator("execute_trajectory", [traj])) {
}
console.log(`Done in ${(now() - t0).toFixed(1)} s`);
await c.setProperty("speed_ratio", 1.0);
await c.setProperty("command_mode", mode.halt);
await node.shutdown();
