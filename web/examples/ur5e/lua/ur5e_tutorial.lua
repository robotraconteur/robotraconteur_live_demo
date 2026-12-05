-- UR5e robot with the Robot Raconteur standard types, in Lua
-- ==========================================================
--
-- This Lua program runs inside a small Linux virtual machine in your browser.
-- Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
--
-- A simulated UR5e robot, a vacuum gripper and an overhead camera run in the same
-- virtual machine. Their drivers use the Robot Raconteur *standard types*
-- (com.robotraconteur.robotics.robot.Robot, ...), so this program would work
-- the same way with a real robot that has a Robot Raconteur driver: only the URL
-- changes. The panel on the right shows the robot.
--
-- This demo uses software emulation and is not reflective of real world
-- Robot Raconteur performance.

local rr = require("robotraconteur")

-- Robot Raconteur arrays: rr.array("double", n), indexed from 1 like Lua tables
local function vec(t)
    local a = rr.array("double", #t)
    for i, v in ipairs(t) do a[i] = v end
    return a
end

local function deg(t)
    local out = {}
    for i = 1, #t do out[i] = string.format("%.0f", math.deg(t[i])) end
    return "[" .. table.concat(out, " ") .. "]"
end

-- Connect to the robot driver
local c = rr.connectService("rr+tcp://localhost:52511?service=robot")

-- robot_info describes the robot: device information, joints and kinematics
local info = c:getProperty("robot_info")
print("Robot: " .. info.device_info.model.name .. " - " .. info.device_info.user_description)
for _, j in ipairs(info.joint_info) do
    local lim = j.joint_limits
    print(string.format("  %-20s %7.1f to %6.1f deg, max %.2f rad/s", j.joint_identifier.name,
        math.deg(lim.lower), math.deg(lim.upper), lim.velocity))
end

-- Enum constants such as RobotCommandMode come from the service definition
local robot_const = c:getConstants("com.robotraconteur.robotics.robot")
local mode = robot_const.RobotCommandMode
local flags = robot_const.RobotStateFlags

-- robot_state is a "wire": the driver streams the latest state.
local state = c:peekWireInValue("robot_state")
print(string.format("Command mode: %d (halt = %d)", state.command_mode, mode.halt))
print("Joint angles (deg): " .. deg(state.joint_position))
print("Enabled: " .. tostring(state.robot_state_flags & flags.enabled ~= 0))

-- To move, select a command mode. Always switch to "halt" first.
-- Enums can be set by name or by number.
c:setProperty("command_mode", "halt")
c:setProperty("command_mode", "jog")

-- jog_freespace moves to joint angles (radians) with a maximum joint speed.
-- The last argument (wait = true) returns when the move is finished.
local function jog_to(q_deg)
    local q = {}
    for i, v in ipairs(q_deg) do q[i] = math.rad(v) end
    c:callFunction("jog_freespace", vec(q), vec({ 1, 1, 1, 1, 1, 1 }), true)
end
jog_to({ 30, -75, 70, -90, -90, 0 })
jog_to({ -30, -90, 90, -60, -90, 90 })
jog_to({ 0, -90, 90, -90, -90, 0 })   -- home

-- The state also has the pose of the robot flange (tool0) relative to the
-- robot base: one com.robotraconteur.geometry.Pose per kinematic chain, with
-- a position (x, y, z in meters) and an orientation quaternion (w, x, y, z).
state = c:peekWireInValue("robot_state")
local pose = state.kin_chain_tcp[1]
local p, q = pose.position, pose.orientation
print(string.format("Flange position (m): x=%.3f y=%.3f z=%.3f", p.x, p.y, p.z))
print(string.format("Flange orientation: w=%.3f x=%.3f y=%.3f z=%.3f", q.w, q.x, q.y, q.z))

-- Back to halt
c:setProperty("command_mode", "halt")
c:close()
print("Done! Try the other examples in the file menu at the top.")
