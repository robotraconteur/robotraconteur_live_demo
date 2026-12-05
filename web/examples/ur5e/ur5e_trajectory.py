# Joint trajectories (execute_trajectory)
# =======================================
#
# Adapted from robotraconteur_training_sim ur5_client_trajectory.py.
# In "trajectory" mode the driver follows a JointTrajectory: a list of
# waypoints with joint positions and times. execute_trajectory returns a
# *generator*: call Next() (or TryNext()) to follow the progress until the
# motion is done. Trajectories sent while one is running are queued.

from RobotRaconteur.Client import *
import numpy as np
import time

c = RRN.ConnectService('rr+tcp://localhost:52511?service=robot')
joint_names = [j.joint_identifier.name for j in c.robot_info.joint_info]

robot_const = RRN.GetConstants("com.robotraconteur.robotics.robot", c)
halt_mode = robot_const["RobotCommandMode"]["halt"]
trajectory_mode = robot_const["RobotCommandMode"]["trajectory"]
JointTrajectoryWaypoint = RRN.GetStructureType("com.robotraconteur.robotics.trajectory.JointTrajectoryWaypoint", c)
JointTrajectory = RRN.GetStructureType("com.robotraconteur.robotics.trajectory.JointTrajectory", c)

c.command_mode = halt_mode
c.command_mode = trajectory_mode


def make_trajectory(joint_positions, times):
    """Waypoints every 50 ms between the given points (waypoints must be under 100 ms apart)"""
    waypoints = []
    for i in range(len(times) - 1):
        n = max(1, int(np.ceil((times[i + 1] - times[i]) / 0.05)))
        for k in range(n):
            s = k / n
            wp = JointTrajectoryWaypoint()
            wp.joint_position = (1 - s) * np.asarray(joint_positions[i]) + s * np.asarray(joint_positions[i + 1])
            wp.time_from_start = times[i] + s * (times[i + 1] - times[i])
            waypoints.append(wp)
    wp = JointTrajectoryWaypoint()
    wp.joint_position = np.asarray(joint_positions[-1], dtype=np.float64)
    wp.time_from_start = times[-1]
    waypoints.append(wp)
    traj = JointTrajectory()
    traj.joint_names = joint_names
    traj.waypoints = waypoints
    return traj


q_start = c.robot_state.PeekInValue()[0].joint_position
q_a = np.deg2rad([40, -70, 100, -120, -90, 0])
q_b = np.deg2rad([-40, -110, 120, -100, -90, 45])

traj = make_trajectory([q_start, q_a, q_b, q_start], [0, 2, 4, 6])
print("Trajectory with", len(traj.waypoints), "waypoints")

c.speed_ratio = 1.0
gen = c.execute_trajectory(traj)
t0 = time.time()
while True:
    res, status = gen.TryNext()
    if not res:
        break   # the generator is closed when the trajectory is done
    print(f"{time.time() - t0:4.1f} s: trajectory time {status.trajectory_time:.2f} s,"
          f" waypoint {status.current_waypoint} of {len(traj.waypoints)}")

# speed_ratio scales the speed: 0.5 is half speed
c.speed_ratio = 2.0
print("Again at double speed")
gen = c.execute_trajectory(traj)
t0 = time.time()
while gen.TryNext()[0]:
    pass
print(f"Done in {time.time() - t0:.1f} s")
c.speed_ratio = 1.0
c.command_mode = halt_mode
