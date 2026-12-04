# Jog the UR5e (jog_freespace and jog_joint)
# ==========================================
#
# Adapted from robotraconteur_training_sim ur5_client_jog_freespace.py.
# "jog" mode is for interactive motion: each call starts a new move, and a new
# call replaces the previous one. The jog buttons in the panel use jog_joint.

from RobotRaconteur.Client import *
import numpy as np
import time

c = RRN.ConnectService('rr+tcp://localhost:52511?service=robot')
robot_const = RRN.GetConstants("com.robotraconteur.robotics.robot", c)
halt_mode = robot_const["RobotCommandMode"]["halt"]
jog_mode = robot_const["RobotCommandMode"]["jog"]

c.command_mode = halt_mode
c.command_mode = jog_mode

start = c.robot_state.PeekInValue()[0].joint_position

# Follow a sine wave on the base joint for 8 seconds, without waiting for each move
t0 = time.time()
while time.time() - t0 < 8:
    t = time.time() - t0
    target = start + 0.4 * np.array([1, 0, 0, 0, 0, 0]) * np.sin(2 * np.pi * t / 4)
    c.jog_freespace(target, np.ones(6), False)
    q = c.robot_state.PeekInValue()[0].joint_position
    print(f"t={t:4.1f} s  base joint {np.rad2deg(q[0]):6.1f} deg")
    time.sleep(0.25)

# jog_joint drives joints at a velocity (rad/s) for a time (s)
c.jog_joint(np.array([0, 0, 0, 0, 0, 0.8]), 1.5, True)
c.jog_joint(np.array([0, 0, 0, 0, 0, -0.8]), 1.5, True)

# Return to the start
c.jog_freespace(start, np.ones(6), True)
c.command_mode = halt_mode
print("Done")
