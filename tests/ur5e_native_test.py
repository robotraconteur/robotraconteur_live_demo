"""Quick native test of guest/ur5e_sandbox.py (no emulator): starts the service, plays the browser on the relay port
(answers camera captures with a generated JPEG) and exercises the robot, gripper and camera with ordinary clients.

    scripts/run_ur5e_native_test.sh
"""

import base64
import io
import json
import os
import socket
import subprocess
import sys
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
GUEST = os.path.join(HERE, "..", "guest")


def fake_browser(stop, log):
    from PIL import Image

    while not stop.is_set():
        try:
            s = socket.create_connection(("127.0.0.1", 29220), timeout=1)
            break
        except OSError:
            time.sleep(0.2)
    s.settimeout(None)
    f = s.makefile("rwb")
    f.write(b'{"event": "hello"}\n')
    f.flush()
    for line in f:
        msg = json.loads(line)
        log.append(msg["event"])
        if msg["event"] == "capture":
            d = msg["data"]
            img = Image.new("RGB", (d["width"], d["height"]), (200, 30, 20))
            b = io.BytesIO()
            img.save(b, "JPEG", quality=90)
            f.write((json.dumps({"event": "frame", "data": {"id": d["id"], "jpeg": base64.b64encode(
                b.getvalue()).decode()}}) + "\n").encode())
            f.flush()
        if stop.is_set():
            break


def main():
    env = dict(os.environ, UR5E_STATS="1")
    proc = subprocess.Popen([sys.executable, os.path.join(GUEST, "ur5e_sandbox.py")], env=env)
    stop = threading.Event()
    events = []
    threading.Thread(target=fake_browser, args=(stop, events), daemon=True).start()
    try:
        from RobotRaconteur.Client import RRN
        from RobotRaconteurCompanion.Util.ImageUtil import ImageUtil
        import RobotRaconteur as RR

        for _ in range(100):
            try:
                c = RRN.ConnectService("rr+tcp://localhost:52511?service=robot")
                break
            except Exception:
                time.sleep(0.5)
        info = c.robot_info
        print("robot:", info.device_info.device.name, [j.joint_identifier.name for j in info.joint_info])
        consts = RRN.GetConstants("com.robotraconteur.robotics.robot", c)
        modes = consts["RobotCommandMode"]
        state = c.robot_state.PeekInValue()[0]
        print("mode", state.command_mode, "q", np.round(state.joint_position, 3), "flags", hex(state.robot_state_flags))
        assert state.command_mode == modes["halt"]

        # jog_freespace
        c.command_mode = modes["jog"]
        target = state.joint_position + np.deg2rad([20, -10, 10, 0, 0, 30])
        t0 = time.time()
        c.jog_freespace(target, np.ones(6), True)
        q = c.robot_state.PeekInValue()[0].joint_position
        print(f"jog_freespace done in {time.time() - t0:.2f} s, error {np.max(np.abs(q - target)):.4f}")
        assert np.max(np.abs(q - target)) < 0.01

        # trajectory
        c.command_mode = modes["halt"]
        c.command_mode = modes["trajectory"]
        JTW = RRN.GetStructureType("com.robotraconteur.robotics.trajectory.JointTrajectoryWaypoint", c)
        JT = RRN.GetStructureType("com.robotraconteur.robotics.trajectory.JointTrajectory", c)
        q0 = c.robot_state.PeekInValue()[0].joint_position
        q1 = np.array([0.0, -1.2, 1.4, -1.8, -1.5708, 0.0])
        wps = []
        for i in range(41):
            wp = JTW()
            wp.joint_position = q0 + (q1 - q0) * i / 40
            wp.time_from_start = i * 0.05
            wps.append(wp)
        traj = JT()
        traj.joint_names = [j.joint_identifier.name for j in info.joint_info]
        traj.waypoints = wps
        gen = c.execute_trajectory(traj)
        t0 = time.time()
        while True:
            res, st = gen.TryNext()
            if not res:
                break
        q = c.robot_state.PeekInValue()[0].joint_position
        print(f"trajectory done in {time.time() - t0:.2f} s, error {np.max(np.abs(q - q1)):.4f}")
        assert np.max(np.abs(q - q1)) < 0.02

        # position command
        c.command_mode = modes["halt"]
        c.command_mode = modes["position_command"]
        cmd_w = c.position_command.Connect()
        state_w = c.robot_state.Connect()
        state_w.WaitInValueValid()
        RJC = RRN.GetStructureType("com.robotraconteur.robotics.robot.RobotJointCommand", c)
        seq = 1
        t0 = time.time()
        while time.time() - t0 < 1.5:
            s = state_w.InValue
            seq += 1
            jc = RJC()
            jc.seqno = seq
            jc.state_seqno = s.seqno
            jc.command = q1 + np.array([0.2, 0, 0, 0, 0, 0]) * (time.time() - t0) / 1.5
            cmd_w.OutValue = jc
            time.sleep(0.02)
        time.sleep(0.3)
        q = c.robot_state.PeekInValue()[0].joint_position
        print("position command q0:", round(q[0], 3))
        assert abs(q[0] - 0.2) < 0.03
        c.command_mode = modes["halt"]

        # Move the TCP onto the red block and pick it
        import general_robotics_toolbox as rox
        from general_robotics_toolbox import general_robotics_toolbox_invkin as invkin
        from RobotRaconteurCompanion.Util.RobotUtil import RobotUtil
        from RobotRaconteurCompanion.Util.GeometryUtil import GeometryUtil
        robot = RobotUtil(client_obj=c).robot_info_to_rox_robot(info, 0)
        g = RRN.ConnectService("rr+tcp://localhost:52521?service=gripper")
        geom = GeometryUtil(client_obj=g)
        T_tcp = geom.transform_to_rox_transform(g.tool_info.tcp)
        cell = json.load(open(os.path.join(GUEST, "ur5e", "cell.json")))
        red = cell["blocks"][0]
        R_down = rox.rot([1, 0, 0], np.pi) @ rox.rot([0, 0, 1], -red["yaw"])
        T_grip = rox.Transform(R_down, np.array(red["position"]) + [0, 0, red["size"] / 2])
        T_flange = T_grip * T_tcp.inv()
        q_cur = c.robot_state.PeekInValue()[0].joint_position
        sols = invkin.ur_invkin(robot, T_flange, q_cur)
        print("ur_invkin solutions:", len(sols))
        q_pick = sols[0]
        c.command_mode = modes["jog"]
        c.jog_freespace(q_pick, np.ones(6) * 2, True)
        time.sleep(0.2)
        g.close()
        time.sleep(0.3)
        gs = g.tool_state.PeekInValue()[0]
        print("gripper flags", hex(gs.tool_state_flags))
        gconsts = RRN.GetConstants("com.robotraconteur.robotics.tool", g)
        assert gs.tool_state_flags & gconsts["ToolStateFlags"]["gripping"]
        c.jog_freespace(q_pick + np.array([0.3, -0.2, 0, 0, 0, 0]), np.ones(6) * 2, True)
        g.open()
        c.command_mode = modes["halt"]

        # Camera
        cam = RRN.ConnectService("rr+tcp://localhost:59823?service=camera")
        t0 = time.time()
        img = cam.capture_frame()
        arr = ImageUtil(client_obj=cam).image_to_array(img)
        print(f"capture_frame {arr.shape} in {time.time() - t0:.2f} s, pixel {arr[0, 0]}")
        assert arr.shape == (480, 640, 3)
        cimg = cam.capture_frame_compressed()
        print("compressed bytes", len(cimg.data))
        K = cam.camera_info.calibration.K
        print("K", np.round(K, 1).tolist())
        p = cam.preview_stream.Connect(-1)
        cam.start_streaming()
        time.sleep(1.5)
        cam.stop_streaming()
        n = p.Available
        print("preview packets", n)
        assert n >= 1
        print("relay events seen:", sorted(set(events)))
        assert "state" in events and "blocks" in events
        print("service checks OK")

        # Run the example programs (and the snapshot warm-up code) as scripts against the native service
        import glob
        import re
        import subprocess as sp
        examples = sorted(glob.glob(os.path.join(HERE, "..", "web", "examples", "ur5e", "*.py")))
        mjs = open(os.path.join(HERE, "..", "tools", "build_state.mjs")).read()
        warm = re.search(r"// The UR5e examples.*?await run\(`(.*?)`\);", mjs, re.S).group(1)
        warm_file = "/tmp/ur5e_warmup.py"
        open(warm_file, "w").write("from RobotRaconteur.Client import *\n" + warm)
        failed = []
        for path in examples + [warm_file]:
            name = os.path.basename(path)
            if name == "ur5e_pick_place.py" or name == "ur5e_gripper.py":
                # These move blocks: start from a clean scene
                reset = socket.create_connection(("127.0.0.1", 29220))
                reset.sendall(b'{"event": "reset_scene"}\n')
                time.sleep(0.5)
                reset.close()
            t0 = time.time()
            r = sp.run([sys.executable, path], capture_output=True, text=True, timeout=300)
            print(f"--- {name}: exit {r.returncode} in {time.time() - t0:.1f} s")
            print("\n".join(r.stdout.splitlines()[-8:]))
            if r.returncode != 0 and name == "ur5e_pick_place.py" and "missed the block" in r.stderr:
                # The fake browser's image has a red square in the middle where there is no block, so the pick
                # misses (tests/test_ur5e.py checks pick and place with real WebGL images)
                print("expected miss with the fake camera image")
                continue
            if r.returncode != 0:
                print(r.stderr[-3000:])
                failed.append(name)
        assert not failed, failed
        print("ALL OK")
    finally:
        stop.set()
        proc.terminate()
        proc.wait(5)


if __name__ == "__main__":
    main()
