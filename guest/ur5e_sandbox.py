"""Simulated UR5e work cell for the v86 browser sandbox: a robot, a vacuum gripper and an overhead camera, served with
the Robot Raconteur standard types, like robotraconteur_training_sim (Gazebo) but without a physics simulator.

  rr+tcp://localhost:52511?service=robot    com.robotraconteur.robotics.robot.Robot    (robotraconteur_abstract_robot)
  rr+tcp://localhost:52521?service=gripper  com.robotraconteur.robotics.tool.Tool
  rr+tcp://localhost:59823?service=camera   com.robotraconteur.imaging.Camera

Each device has its own Robot Raconteur node (and TCP port), all in this one process so they share the simulated
world: the robot joints, the blocks on the table and the block held by the gripper.

The browser draws the cell with three.js and also renders the camera images. It connects to a relay port (default
29220) through the v86 virtual network. Newline-delimited JSON:

Guest -> browser:
    {"event": "state", "data": {"q": [6], "mode": str, "enabled": bool, "ready": bool, "error": bool,
                                 "tcp": [x, y, z], "gripper": {"closed": bool, "attached": str|null},
                                 "blocks": [...] (only while a block is held)}}
    {"event": "blocks", "data": [{"name", "color": [r, g, b], "size", "position": [3], "quaternion": [w, x, y, z]}]}
    {"event": "capture", "data": {"id": int, "width": int, "height": int, "quality": float}}
Browser -> guest:
    {"event": "hello"}                                   send the full state
    {"event": "frame", "data": {"id": int, "jpeg": base64 str}}   reply to capture
    {"event": "frame_error", "data": {"id": int, "error": str}}
    {"event": "jog", "data": {"joint": int, "dir": -1|1}}  jog one joint briefly (repeat while a button is held)
    {"event": "jog_stop"}
    {"event": "enable"}, {"event": "disable"}, {"event": "halt"}, {"event": "reset_errors"}
    {"event": "gripper", "data": {"close": bool}}
    {"event": "reset_scene"}                             blocks back to their start positions, robot to home
"""

import asyncio
import base64
import io
import json
import os
import sys
import threading
import time
import traceback

import numpy as np
import RobotRaconteur as RR
import RobotRaconteurCompanion as RRC
import general_robotics_toolbox as rox
from RobotRaconteurCompanion.Util.InfoFileLoader import InfoFileLoader
from RobotRaconteurCompanion.Util.AttributesUtil import AttributesUtil
from RobotRaconteurCompanion.Util.DateTimeUtil import DateTimeUtil
from RobotRaconteurCompanion.Util.GeometryUtil import GeometryUtil
from RobotRaconteurCompanion.Util.SensorDataUtil import SensorDataUtil
from robotraconteur_abstract_robot import AbstractRobot

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.environ.get("UR5E_CONFIG_DIR", os.path.join(HERE, "ur5e"))
RELAY_PORT = int(os.environ.get("UR5E_RELAY_PORT", "29220"))
ROBOT_PORT = int(os.environ.get("UR5E_ROBOT_PORT", "52511"))
GRIPPER_PORT = int(os.environ.get("UR5E_GRIPPER_PORT", "52521"))
CAMERA_PORT = int(os.environ.get("UR5E_CAMERA_PORT", "59823"))
# The emulated CPU is 50-100x slower than a real one: run the driver loop slower than a real driver (100-500 Hz)
UPDATE_PERIOD = float(os.environ.get("UR5E_UPDATE_PERIOD", "0.05"))
# The driver's clock moves at most this much between two readings, so the robot pauses when the emulator stalls
MAX_CLOCK_STEP = float(os.environ.get("UR5E_MAX_CLOCK_STEP", "0.1"))
STATE_PERIOD = float(os.environ.get("UR5E_STATE_PERIOD", "0.066"))
CAPTURE_TIMEOUT = float(os.environ.get("UR5E_CAPTURE_TIMEOUT", "10"))
HOME_Q = np.array([0.0, -1.5708, 1.5708, -1.5708, -1.5708, 0.0])


def log(msg):
    print(f"[ur5e_sandbox {time.monotonic():.3f}] {msg}", flush=True)


def load_text(name):
    with open(os.path.join(CONFIG_DIR, name)) as f:
        return f.read()


def make_node(name):
    node = RR.RobotRaconteurNode()
    node.Init()
    RRC.RegisterStdRobDefServiceTypes(node)
    return node


def quat_mul(a, b):
    w1, x1, y1, z1 = a
    w2, x2, y2, z2 = b
    return np.array([w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2])


def yaw_quat(yaw):
    return np.array([np.cos(yaw / 2), 0.0, 0.0, np.sin(yaw / 2)])


# ---------------------------------------------------------------------------------------------------------------
# Simulated world


class World:
    """Blocks on the table and the vacuum gripper attachment. Poses are rox.Transform in the world (= robot base)"""

    def __init__(self, cell):
        self.cell = cell
        self.lock = threading.RLock()
        self.gripper_tcp = rox.Transform(np.eye(3), [0.0, 0.0, cell["gripper_tcp_z"]])
        self.blocks = {}
        self.attached = None   # (name, T_tcp_block)
        self.vacuum = False
        self.version = 0
        self.reset()

    def reset(self):
        with self.lock:
            self.blocks = {}
            for b in self.cell["blocks"]:
                self.blocks[b["name"]] = {
                    "name": b["name"], "color": b["color"], "size": b["size"],
                    "T": rox.Transform(rox.rot([0, 0, 1], b.get("yaw", 0.0)), b["position"]),
                }
            self.attached = None
            self.vacuum = False
            self.version += 1

    def tcp_transform(self, T_flange):
        return T_flange * self.gripper_tcp

    def update_attached(self, T_flange):
        with self.lock:
            if self.attached is None:
                return False
            name, T_rel = self.attached
            self.blocks[name]["T"] = self.tcp_transform(T_flange) * T_rel
            return True

    def grip(self, T_flange):
        """Suction on: pick the block whose top face touches the cup. Returns the block name or None"""
        with self.lock:
            self.vacuum = True
            if self.attached is not None:
                return self.attached[0]
            T_tcp = self.tcp_transform(T_flange)
            best, best_d = None, None
            for b in self.blocks.values():
                half = b["size"] / 2
                # Contact point on the block surface: the TCP in the block frame must be on/near the top face
                p = b["T"].R.T @ (T_tcp.p - b["T"].p)
                if abs(p[0]) <= half + 0.01 and abs(p[1]) <= half + 0.01 and -0.01 <= p[2] - half <= 0.02:
                    # The cup must point roughly down onto the face
                    if np.dot(T_tcp.R[:, 2], b["T"].R[:, 2]) < -0.8:
                        d = np.linalg.norm(p[:2])
                        if best is None or d < best_d:
                            best, best_d = b["name"], d
            if best is not None:
                self.attached = (best, T_tcp.inv() * self.blocks[best]["T"])
                self.version += 1
            return best

    def release(self):
        """Suction off: the held block drops onto the table or the block below it and settles level"""
        with self.lock:
            self.vacuum = False
            if self.attached is None:
                return None
            name = self.attached[0]
            self.attached = None
            b = self.blocks[name]
            T = b["T"]
            # Keep only the rotation about world z (the block lands flat)
            x = T.R[:, 0]
            yaw = np.arctan2(x[1], x[0])
            half = b["size"] / 2
            z = half
            for o in self.blocks.values():
                if o is b:
                    continue
                d = T.p[:2] - o["T"].p[:2]
                if np.all(np.abs(d) < (half + o["size"] / 2) * 0.9) and o["T"].p[2] < T.p[2]:
                    z = max(z, o["T"].p[2] + o["size"] / 2 + half)
            table = self.cell["table"]
            on_table = np.all(np.abs(T.p[:2] - np.array(table["center"])) <= np.array(table["size"]) / 2)
            if not on_table and z == half:
                z = half - 0.0   # off the table edge: leave it at table height (no floor in this cell)
            b["T"] = rox.Transform(rox.rot([0, 0, 1], yaw), [T.p[0], T.p[1], z])
            self.version += 1
            return name

    def blocks_json(self):
        with self.lock:
            out = []
            for b in self.blocks.values():
                q = rox.R2q(b["T"].R)
                out.append({"name": b["name"], "color": list(b["color"]), "size": b["size"],
                            "position": [float(v) for v in b["T"].p], "quaternion": [float(v) for v in q]})
            return out


# ---------------------------------------------------------------------------------------------------------------
# Robot driver (robotraconteur_abstract_robot)


class SimUR5e(AbstractRobot):
    """A simulated UR5e. The joints move toward the command at up to the joint velocity limits."""

    def __init__(self, robot_info, node, world):
        self._clock_lock = threading.Lock()
        self._clock_real = None
        self._clock = 0.0
        super().__init__(robot_info, 6, node=node)
        self._uses_homing = False
        self._has_position_command = True
        self._has_velocity_command = False
        self._has_jog_command = True
        self._update_period = UPDATE_PERIOD
        # The emulated machine can stall for a moment (page busy, snapshot restore); don't fault on that
        self._communication_timeout = 5.0
        self._trajectory_error_tol = np.deg2rad(20.0)
        self._world = world
        self._sim_q = HOME_Q.copy()
        self._sim_target = HOME_Q.copy()
        self._sim_enabled = True
        self._sim_last = None
        self._v_max = np.array([j.joint_limits.velocity for j in robot_info.joint_info])
        self._flange = rox.fwdkin(self._rox_robots[0], self._sim_q)
        self.timestep_stats = []

    def _perf_counter(self):
        """The driver's clock: AbstractRobot takes every time (loop, trajectories, jogs, timeouts) from here.

        It follows the real clock, but moves at most MAX_CLOCK_STEP between two readings. When the emulated machine
        stalls (a slow or busy host), the robot and its trajectory pause together. With the real clock the trajectory
        time would run on while the simulated joints stand still, and the trajectory would fail its tolerance check
        ("Trajectory tolerance failure") after a stall of about a quarter second."""
        with self._clock_lock:
            real = time.perf_counter()
            if self._clock_real is not None:
                self._clock += min(real - self._clock_real, MAX_CLOCK_STEP)
            self._clock_real = real
            return self._clock

    def _run_timestep(self, now):
        t0 = time.perf_counter()
        dt = 0.0 if self._sim_last is None else min(now - self._sim_last, 0.5)
        self._sim_last = now
        with self._lock:
            if self._command_mode in (self._robot_command_mode["halt"], self._robot_command_mode["invalid_state"]) \
                    or not self._sim_enabled:
                self._sim_target = self._sim_q.copy()
            gen = self._jog_trajectory_generator
            if self._command_mode == self._robot_command_mode["jog"] and gen is not None \
                    and now - self._jog_start_time > gen.t_final:
                # The jog ends in this timestep and AbstractRobot reports it done without sending the last point of
                # the trajectory, so go to the exact end position first (a late timestep would stop short)
                ok, cmd = gen.get_command(gen.t_final)
                if ok:
                    self._sim_target = np.array(cmd.command_position, dtype=np.float64)
            step =np.clip(self._sim_target - self._sim_q, -self._v_max * dt, self._v_max * dt)
            self._sim_q = self._sim_q + step
            self._joint_position = self._sim_q.copy()
            self._joint_velocity = step / dt if dt > 0 else np.zeros(6)
            self._flange = rox.fwdkin(self._rox_robots[0], self._sim_q)
            self._endpoint_pose = [self._geometry_util.rox_transform_to_pose(self._flange)]
            self._enabled = self._sim_enabled
            self._ready = True
            self._error = False
            self._stopped = False
            self._last_joint_state = now
            self._last_robot_state = now
            self._last_endpoint_state = now
        self._world.update_attached(self._flange)
        super()._run_timestep(now)
        self.timestep_stats.append(time.perf_counter() - t0)
        if len(self.timestep_stats) > 200:
            del self.timestep_stats[:100]

    def _send_robot_command(self, now, joint_pos_cmd, joint_vel_cmd):
        if joint_pos_cmd is not None:
            self._sim_target = np.array(joint_pos_cmd, dtype=np.float64)
            self._position_command = self._sim_target
        else:
            self._position_command = None

    def _send_disable(self, handler):
        self._sim_enabled = False
        handler(None)

    def _send_enable(self, handler):
        self._sim_enabled = True
        handler(None)

    def _send_reset_errors(self, handler):
        handler(None)

    # Helpers for the browser relay

    def sim_reset(self):
        with self._lock:
            self._command_mode = self._robot_command_mode["halt"]
            self._sim_q = HOME_Q.copy()
            self._sim_target = HOME_Q.copy()
            self._sim_enabled = True

    def mode_name(self):
        m = self._command_mode
        for k, v in self._robot_command_mode.items():
            if v == m:
                return k
        return str(m)

    def ui_jog(self, joint, direction):
        """Jog one joint from the panel buttons: switches halt -> jog if needed"""
        with self._lock:
            mode = self._command_mode
        if mode != self._robot_command_mode["jog"]:
            if mode not in (self._robot_command_mode["halt"], self._robot_command_mode["invalid_state"]):
                raise RR.InvalidOperationException(
                    f"the robot is in {self.mode_name()} mode; switch it to halt (or jog) to use the jog buttons")
            self.command_mode = self._robot_command_mode["halt"]
            self.command_mode = self._robot_command_mode["jog"]
        vel = np.zeros(6)
        vel[joint] = 0.5 * float(np.sign(direction))
        self.async_jog_joint(vel, 0.3, False, lambda err: None)


# ---------------------------------------------------------------------------------------------------------------
# Vacuum gripper (com.robotraconteur.robotics.tool.Tool)


class SimVacuumGripper:
    def __init__(self, tool_info, node, world, robot):
        self._node = node
        self._world = world
        self._robot = robot
        self._tool_info = tool_info
        self._dt = DateTimeUtil(node)
        self._consts = node.GetConstants("com.robotraconteur.robotics.tool")
        self._flags = self._consts["ToolStateFlags"]
        self._state_type = node.GetStructureType("com.robotraconteur.robotics.tool.ToolState")
        self._isoch_info_type = node.GetStructureType("com.robotraconteur.device.isoch.IsochInfo")
        self._seqno = 0
        self._enabled = True
        self._lock = threading.Lock()
        self._state_broadcaster = None
        self._clock_broadcaster = None
        self._keep_going = True
        self.missed = False

    def RRServiceObjectInit(self, context, service_path):
        self._downsampler = RR.BroadcastDownsampler(context, 0)
        self._downsampler.AddWireBroadcaster(self.tool_state)
        self._downsampler.AddPipeBroadcaster(self.tool_state_sensor_data)
        self._downsampler.AddWireBroadcaster(self.device_clock_now)
        self._state_broadcaster = self.tool_state
        threading.Thread(target=self._loop, daemon=True).start()

    @property
    def device_info(self):
        return self._tool_info.device_info

    @property
    def tool_info(self):
        return self._tool_info

    @property
    def isoch_info(self):
        info = self._isoch_info_type()
        info.update_rate = 1.0 / 0.1
        info.max_downsample = 100
        info.isoch_epoch = self._dt.TimeSpec2Now(self._tool_info.device_info)
        return info

    @property
    def isoch_downsample(self):
        return self._downsampler.GetClientDownsample(RR.ServerEndpoint.GetCurrentEndpoint())

    @isoch_downsample.setter
    def isoch_downsample(self, value):
        self._downsampler.SetClientDownsample(RR.ServerEndpoint.GetCurrentEndpoint(), value)

    def _check_enabled(self):
        if not self._enabled:
            raise RR.InvalidOperationException("Gripper is disabled")

    def close(self):
        """Turn the suction on. A block is picked if the suction cup touches its top face."""
        self._check_enabled()
        name = self._world.grip(self._robot._flange)
        self.missed = name is None
        return None

    def open(self):
        """Turn the suction off, releasing the held block"""
        self._check_enabled()
        self._world.release()
        self.missed = False

    def halt(self):
        pass

    def setf_command(self, command):
        if command <= 0.5:
            self.close()
        else:
            self.open()

    def enable(self):
        self._enabled = True

    def disable(self):
        self._enabled = False

    def reset_errors(self):
        pass

    def home(self):
        raise RR.NotImplementedException("The vacuum gripper does not need homing")

    def getf_param(self, param_name):
        raise RR.InvalidArgumentException(f"Unknown parameter {param_name}")

    def setf_param(self, param_name, value):
        raise RR.InvalidArgumentException(f"Unknown parameter {param_name}")

    def make_state(self):
        s = self._state_type()
        s.ts = self._dt.TimeSpec3Now()
        self._seqno += 1
        s.seqno = self._seqno
        w = self._world
        flags = self._flags["ready"]
        if self._enabled:
            flags |= self._flags["enabled"]
        if w.vacuum:
            flags |= self._flags["closed"]
            if w.attached is not None:
                flags |= self._flags["gripping"]
            elif self.missed:
                flags |= self._flags["missed"]
        else:
            flags |= self._flags["opened"]
        s.tool_state_flags = flags
        s.position = 0.0 if w.vacuum else 1.0
        s.command = 0.0 if w.vacuum else 1.0
        s.sensor = np.array([1.0 if w.attached is not None else 0.0])
        return s

    def _loop(self):
        while self._keep_going:
            try:
                step = RR.BroadcastDownsamplerStep(self._downsampler)
                with step:
                    self.tool_state.OutValue = self.make_state()
            except Exception:
                traceback.print_exc()
            time.sleep(0.1)


# ---------------------------------------------------------------------------------------------------------------
# Camera (com.robotraconteur.imaging.Camera); frames are rendered by the browser


class FrameProvider:
    """Requests camera frames from the browser over the relay"""

    def __init__(self, relay):
        self.relay = relay
        self.lock = threading.Lock()
        self.next_id = 1
        self.pending = {}

    def request(self, width, height, quality=0.9):
        with self.lock:
            fid = self.next_id
            self.next_id += 1
            ev = threading.Event()
            self.pending[fid] = [ev, None, None]
        if not self.relay.send_to_renderer({"event": "capture", "data": {"id": fid, "width": width,
                                                                          "height": height, "quality": quality}}):
            with self.lock:
                self.pending.pop(fid, None)
            raise RR.OperationFailedException(
                "No camera view: the 3D view of the UR5e page renders the camera images, and it is not open")
        if not ev.wait(CAPTURE_TIMEOUT):
            with self.lock:
                self.pending.pop(fid, None)
            raise RR.OperationFailedException("Timed out waiting for the browser to render the camera image")
        with self.lock:
            _, data, err = self.pending.pop(fid)
        if err:
            raise RR.OperationFailedException(f"Camera rendering failed: {err}")
        return data

    def on_frame(self, fid, jpeg=None, error=None):
        with self.lock:
            p = self.pending.get(fid)
            if p is None:
                return
            p[1] = jpeg
            p[2] = error
            p[0].set()


class SimCamera:
    def __init__(self, camera_info, node, frames, width, height):
        self._node = node
        self._camera_info = camera_info
        self._frames = frames
        self._width = width
        self._height = height
        self._dt = DateTimeUtil(node)
        self._sensor_util = SensorDataUtil(node)
        self._image_type = node.GetStructureType("com.robotraconteur.image.Image")
        self._image_info_type = node.GetStructureType("com.robotraconteur.image.ImageInfo")
        self._compressed_image_type = node.GetStructureType("com.robotraconteur.image.CompressedImage")
        self._camera_state_type = node.GetStructureType("com.robotraconteur.imaging.CameraState")
        self._isoch_info_type = node.GetStructureType("com.robotraconteur.device.isoch.IsochInfo")
        self._image_consts = node.GetConstants("com.robotraconteur.image")
        self._camera_consts = node.GetConstants("com.robotraconteur.imaging")
        self._seqno = 0
        self._streaming = False
        self._stream_thread = None
        self._lock = threading.Lock()
        self._trigger_mode = self._camera_consts["TriggerMode"]["software"]
        self.stream_period = float(os.environ.get("UR5E_CAMERA_STREAM_PERIOD", "0.5"))

    def RRServiceObjectInit(self, context, service_path):
        self._downsampler = RR.BroadcastDownsampler(context, 0)
        self._downsampler.AddPipeBroadcaster(self.frame_stream)
        self._downsampler.AddPipeBroadcaster(self.frame_stream_compressed)
        self._downsampler.AddPipeBroadcaster(self.preview_stream)
        self._downsampler.AddWireBroadcaster(self.device_clock_now)
        self._downsampler.AddWireBroadcaster(self.camera_state)
        self.frame_stream.MaxBacklog = 2
        self.frame_stream_compressed.MaxBacklog = 2
        self.preview_stream.MaxBacklog = 2

    @property
    def device_info(self):
        return self._camera_info.device_info

    @property
    def camera_info(self):
        return self._camera_info

    @property
    def capabilities(self):
        caps = self._camera_consts["Capabilities"]
        return caps["still"] | caps["stream"] | caps["preview"] | caps["software_trigger"]

    @property
    def trigger_mode(self):
        return self._trigger_mode

    @trigger_mode.setter
    def trigger_mode(self, value):
        self._trigger_mode = value

    @property
    def param_info(self):
        return []

    def getf_param(self, param_name):
        if param_name == "image_width":
            return RR.VarValue(self._width, "int32")
        if param_name == "image_height":
            return RR.VarValue(self._height, "int32")
        raise RR.InvalidArgumentException(f"Unknown parameter {param_name}")

    def setf_param(self, param_name, value):
        raise RR.InvalidArgumentException(f"Parameter {param_name} is read only or unknown")

    @property
    def isoch_info(self):
        info = self._isoch_info_type()
        info.update_rate = 1.0 / self.stream_period
        info.max_downsample = 100
        info.isoch_epoch = self._dt.TimeSpec2Now(self._camera_info.device_info)
        return info

    @property
    def isoch_downsample(self):
        return self._downsampler.GetClientDownsample(RR.ServerEndpoint.GetCurrentEndpoint())

    @isoch_downsample.setter
    def isoch_downsample(self, value):
        self._downsampler.SetClientDownsample(RR.ServerEndpoint.GetCurrentEndpoint(), value)

    def _image_info(self, encoding, step):
        info = self._image_info_type()
        with self._lock:
            self._seqno += 1
            seqno = self._seqno
        info.data_header = self._sensor_util.FillSensorDataHeader(self._camera_info.device_info, seqno)
        info.width = self._width
        info.height = self._height
        info.step = step
        info.encoding = encoding
        return info

    def _jpeg(self):
        return self._frames.request(self._width, self._height)

    def _decode(self, jpeg):
        from PIL import Image as PILImage
        img = PILImage.open(io.BytesIO(jpeg)).convert("RGB")
        if img.size != (self._width, self._height):
            img = img.resize((self._width, self._height))
        return np.frombuffer(img.tobytes(), dtype=np.uint8)

    def _make_image(self, jpeg):
        img = self._image_type()
        img.image_info = self._image_info(self._image_consts["ImageEncoding"]["rgb888"], self._width * 3)
        img.data = self._decode(jpeg)
        return img

    def _make_compressed(self, jpeg):
        img = self._compressed_image_type()
        img.image_info = self._image_info(self._image_consts["ImageEncoding"]["compressed"], 0)
        img.data = np.frombuffer(jpeg, dtype=np.uint8)
        return img

    def capture_frame(self):
        """Capture an RGB image (encoding rgb888). The browser renders it from the camera's viewpoint."""
        return self._make_image(self._jpeg())

    def capture_frame_compressed(self):
        """Capture a JPEG compressed image"""
        return self._make_compressed(self._jpeg())

    def trigger(self):
        self._stream_one()

    def start_streaming(self):
        with self._lock:
            if self._streaming:
                raise RR.InvalidOperationException("Already streaming")
            self._streaming = True
            self._stream_thread = threading.Thread(target=self._stream_loop, daemon=True)
            self._stream_thread.start()

    def stop_streaming(self):
        with self._lock:
            if not self._streaming:
                raise RR.InvalidOperationException("Not streaming")
            self._streaming = False

    def _stream_one(self):
        jpeg = self._jpeg()
        step = RR.BroadcastDownsamplerStep(self._downsampler)
        with step:
            compressed = self._make_compressed(jpeg)
            self.preview_stream.AsyncSendPacket(compressed, lambda: None)
            self.frame_stream_compressed.AsyncSendPacket(compressed, lambda: None)
            if self.frame_stream.ActivePipeEndpointCount > 0:
                self.frame_stream.AsyncSendPacket(self._make_image(jpeg), lambda: None)

    def _stream_loop(self):
        while self._streaming:
            t0 = time.monotonic()
            try:
                self._stream_one()
            except Exception as e:
                log(f"camera streaming: {e}")
                time.sleep(1.0)
            time.sleep(max(0.0, self.stream_period - (time.monotonic() - t0)))


# ---------------------------------------------------------------------------------------------------------------
# Browser relay


class Relay:
    def __init__(self, port):
        self.port = port
        self.clients = []   # writers, most recent last
        self.loop = None
        self.handlers = {}

    def start(self):
        ready = threading.Event()

        def run():
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)

            async def serve():
                return await asyncio.start_server(self._handle, "0.0.0.0", self.port)

            self.loop.run_until_complete(serve())
            ready.set()
            self.loop.run_forever()

        threading.Thread(target=run, daemon=True).start()
        ready.wait()

    def _write(self, writer, line):
        try:
            writer.write(line)
        except Exception:
            if writer in self.clients:
                self.clients.remove(writer)

    def broadcast(self, msg):
        if not self.clients or self.loop is None:
            return
        line = (json.dumps(msg) + "\n").encode()
        self.loop.call_soon_threadsafe(lambda: [self._write(w, line) for w in list(self.clients)])

    def send_to_renderer(self, msg):
        """Send to the most recently connected browser (it renders camera frames). False if none is connected."""
        if not self.clients or self.loop is None:
            return False
        w = self.clients[-1]
        line = (json.dumps(msg) + "\n").encode()
        self.loop.call_soon_threadsafe(self._write, w, line)
        return True

    async def _handle(self, reader, writer):
        self.clients.append(writer)
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                h = self.handlers.get(msg.get("event"))
                if h is None:
                    continue
                try:
                    r = h(msg.get("data"), writer)
                    if r is not None:
                        writer.write((json.dumps(r) + "\n").encode())
                except Exception as e:
                    writer.write((json.dumps({"event": "notice", "data": str(e)}) + "\n").encode())
        except (ConnectionError, OSError):
            pass
        finally:
            if writer in self.clients:
                self.clients.remove(writer)
            try:
                writer.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------------------------------------------


def camera_info_from_cell(node, cell, base_info):
    """Fill the calibration (intrinsics from the field of view, pose of the optical frame) from cell.json"""
    geom = GeometryUtil(node)
    cam = cell["camera"]
    w, h = cam["width"], cam["height"]
    fy = (h / 2.0) / np.tan(np.deg2rad(cam["vertical_fov_deg"]) / 2.0)
    fx = fy
    calib_type = node.GetStructureType("com.robotraconteur.imaging.camerainfo.CameraCalibration")
    calib = calib_type()
    calib.image_size = geom.wh_to_size2d([w, h], dtype=np.int32)
    calib.K = np.array([[fx, 0.0, w / 2.0], [0.0, fy, h / 2.0], [0.0, 0.0, 1.0]])
    dist_type = node.GetStructureType("com.robotraconteur.imaging.camerainfo.PlumbBobDistortionInfo")
    dist = dist_type()
    dist.k1 = dist.k2 = dist.p1 = dist.p2 = dist.k3 = 0.0
    calib.distortion_info = RR.VarValue(dist, "com.robotraconteur.imaging.camerainfo.PlumbBobDistortionInfo")
    r, p, y = cam["rpy"]
    R = rox.rot([0, 0, 1], y) @ rox.rot([0, 1, 0], p) @ rox.rot([1, 0, 0], r)
    calib.camera_pose = geom.rox_transform_to_named_pose(rox.Transform(R, cam["position"], "world", "camera"))
    base_info.calibration = calib
    return base_info


def main():
    t_start = time.monotonic()
    cell = json.loads(load_text("cell.json"))
    world = World(cell)
    relay = Relay(RELAY_PORT)
    relay.start()
    frames = FrameProvider(relay)

    # Robot
    robot_node = make_node("ur5e_robot")
    robot_info, _ = InfoFileLoader(robot_node).LoadInfoFileFromString(
        load_text("ur5e_robot_info.yml"), "com.robotraconteur.robotics.robot.RobotInfo", "device")
    robot = SimUR5e(robot_info, robot_node, world)
    robot._start_robot()
    robot_setup = RR.ServerNodeSetup("ur5e_robot", ROBOT_PORT, node=robot_node, argv=[sys.argv[0]])
    ctx = robot_node.RegisterService("robot", "com.robotraconteur.robotics.robot.Robot", robot)
    ctx.SetServiceAttributes(AttributesUtil(robot_node).GetDefaultServiceAttributesFromDeviceInfo(
        robot_info.device_info))

    # Gripper
    gripper_node = make_node("ur5e_gripper")
    tool_info, _ = InfoFileLoader(gripper_node).LoadInfoFileFromString(
        load_text("ur5e_gripper_info.yml"), "com.robotraconteur.robotics.tool.ToolInfo", "device")
    tool_info.tcp = GeometryUtil(gripper_node).xyz_rpy_to_transform([0.0, 0.0, cell["gripper_tcp_z"]], [0, 0, 0])
    gripper = SimVacuumGripper(tool_info, gripper_node, world, robot)
    gripper_setup = RR.ServerNodeSetup("ur5e_gripper", GRIPPER_PORT, node=gripper_node, argv=[sys.argv[0]])
    ctx = gripper_node.RegisterService("gripper", "com.robotraconteur.robotics.tool.Tool", gripper)
    ctx.SetServiceAttributes(AttributesUtil(gripper_node).GetDefaultServiceAttributesFromDeviceInfo(
        tool_info.device_info))

    # Camera
    camera_node = make_node("camera")
    camera_info, _ = InfoFileLoader(camera_node).LoadInfoFileFromString(
        load_text("camera_info.yml"), "com.robotraconteur.imaging.camerainfo.CameraInfo", "device")
    camera_info = camera_info_from_cell(camera_node, cell, camera_info)
    camera = SimCamera(camera_info, camera_node, frames, cell["camera"]["width"], cell["camera"]["height"])
    camera_setup = RR.ServerNodeSetup("com.robotraconteur.imaging.camera", CAMERA_PORT, node=camera_node,
                                      argv=[sys.argv[0]])
    ctx = camera_node.RegisterService("camera", "com.robotraconteur.imaging.Camera", camera)
    ctx.SetServiceAttributes(AttributesUtil(camera_node).GetDefaultServiceAttributesFromDeviceInfo(
        camera_info.device_info))

    # Relay handlers (run on the relay's asyncio thread; keep them short)
    sent_version = [-1]

    def full_state(_data, writer):
        sent_version[0] = -1
        return {"event": "blocks", "data": world.blocks_json()}

    def on_frame(data, _w):
        frames.on_frame(int(data["id"]), jpeg=base64.b64decode(data["jpeg"]))

    def on_frame_error(data, _w):
        frames.on_frame(int(data["id"]), error=str(data.get("error", "error")))

    def on_jog(data, _w):
        robot.ui_jog(int(data["joint"]), int(data["dir"]))

    def on_jog_stop(_data, _w):
        if robot.command_mode == robot._robot_command_mode["jog"]:
            robot.async_jog_joint(np.zeros(6), 0.05, False, lambda err: None)

    def on_enable(_data, _w):
        robot._sim_enabled = True

    def on_disable(_data, _w):
        robot._sim_enabled = False

    def on_halt(_data, _w):
        robot.command_mode = robot._robot_command_mode["halt"]

    def on_gripper(data, _w):
        if data.get("close"):
            gripper.close()
        else:
            gripper.open()

    def on_reset(_data, _w):
        robot.sim_reset()
        world.reset()

    relay.handlers.update({
        "hello": full_state, "frame": on_frame, "frame_error": on_frame_error, "jog": on_jog,
        "jog_stop": on_jog_stop, "enable": on_enable, "disable": on_disable, "halt": on_halt,
        "reset_errors": on_halt, "gripper": on_gripper, "reset_scene": on_reset,
    })

    log(f"UR5e sandbox ready in {time.monotonic() - t_start:.1f} s: robot :{ROBOT_PORT}, gripper :{GRIPPER_PORT}, "
        f"camera :{CAMERA_PORT}, relay :{RELAY_PORT}, update period {UPDATE_PERIOD} s")

    # Publish the simulation state to the browser
    last_stats = time.monotonic()
    try:
        while True:
            t0 = time.monotonic()
            try:
                if relay.clients:
                    with robot._lock:
                        q = robot._sim_q.copy()
                        mode = robot.mode_name()
                        enabled = robot._sim_enabled
                        flange = robot._flange
                    tcp = world.tcp_transform(flange).p
                    with world.lock:
                        attached = world.attached[0] if world.attached else None
                        state = {"q": [round(float(v), 5) for v in q], "mode": mode, "enabled": enabled,
                                 "ready": True, "error": False, "tcp": [round(float(v), 4) for v in tcp],
                                 "gripper": {"closed": world.vacuum, "attached": attached}}
                        if attached is not None:
                            state["blocks"] = world.blocks_json()
                        version = world.version
                    relay.broadcast({"event": "state", "data": state})
                    if version != sent_version[0]:
                        sent_version[0] = version
                        relay.broadcast({"event": "blocks", "data": world.blocks_json()})
                if os.environ.get("UR5E_STATS") and time.monotonic() - last_stats > 10:
                    last_stats = time.monotonic()
                    s = list(robot.timestep_stats)
                    if s:
                        log(f"robot timestep: mean {1000 * np.mean(s):.1f} ms, max {1000 * np.max(s):.1f} ms")
            except Exception:
                traceback.print_exc()
            time.sleep(max(0.01, STATE_PERIOD - (time.monotonic() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        robot._close()
        for s in (camera_setup, gripper_setup, robot_setup):
            s.ReleaseNode()


if __name__ == "__main__":
    main()
