# Stream camera images (preview_stream pipe)
# ==========================================
#
# Adapted from robotraconteur_training_sim camera_client_image_preview.py.
# A "pipe" streams packets from the service. Connect to preview_stream
# (JPEG compressed images), then start_streaming(). PacketReceivedEvent calls
# a function on a Robot Raconteur thread for each new packet.
#
# The robot moves meanwhile, and the stream shows it. The emulated computer
# streams about 2 images per second.

from RobotRaconteur.Client import *
from IPython.display import display, Image as ShowImage
import numpy as np
import time

cam = RRN.ConnectService('rr+tcp://localhost:59823?service=camera')
robot = RRN.ConnectService('rr+tcp://localhost:52511?service=robot')
mode = RRN.GetConstants("com.robotraconteur.robotics.robot", robot)["RobotCommandMode"]

frames = []


def new_frame(pipe_ep):
    # Read all available packets; keep the newest
    while pipe_ep.Available > 0:
        img = pipe_ep.ReceivePacket()
        frames.append((time.time(), img.data.tobytes()))


p = cam.preview_stream.Connect(-1)
p.PacketReceivedEvent += new_frame
cam.start_streaming()

robot.command_mode = mode["halt"]
robot.command_mode = mode["jog"]
home = np.deg2rad([0, -90, 90, -90, -90, 0])
robot.jog_freespace(home + np.deg2rad([45, 20, 0, 0, 0, 0]), np.ones(6) * 0.5, True)
robot.jog_freespace(home + np.deg2rad([-45, 20, 0, 0, 0, 0]), np.ones(6) * 0.5, True)
robot.jog_freespace(home, np.ones(6), True)
robot.command_mode = mode["halt"]

cam.stop_streaming()
p.Close()

print(f"Received {len(frames)} images")
if frames:
    dt = frames[-1][0] - frames[0][0]
    if len(frames) > 1:
        print(f"About {(len(frames) - 1) / dt:.1f} images per second")
    # Show three of them
    for t, jpeg in frames[:: max(1, len(frames) // 3)][:3]:
        display(ShowImage(data=jpeg, format="jpeg", width=240))
