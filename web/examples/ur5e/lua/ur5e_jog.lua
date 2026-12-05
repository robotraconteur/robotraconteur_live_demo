-- Jog the UR5e (jog_freespace and jog_joint)
-- ==========================================
--
-- "jog" mode is for interactive motion: each call starts a new move, and a new
-- call replaces the previous one. The jog buttons in the panel use jog_joint.

local rr = require("robotraconteur")

local function vec(t)
    local a = rr.array("double", #t)
    for i, v in ipairs(t) do a[i] = v end
    return a
end

local c = rr.connectService("rr+tcp://localhost:52511?service=robot")

c:setProperty("command_mode", "halt")
c:setProperty("command_mode", "jog")

local start = c:peekWireInValue("robot_state").joint_position
local max_vel = vec({ 1, 1, 1, 1, 1, 1 })

-- Follow a sine wave on the base joint for 8 seconds, without waiting for each move
local t0 = rr.time()
while rr.time() - t0 < 8 do
    local t = rr.time() - t0
    local target = start:copy()
    target[1] = start[1] + 0.4 * math.sin(2 * math.pi * t / 4)
    c:callFunction("jog_freespace", target, max_vel, false)
    local q = c:peekWireInValue("robot_state").joint_position
    print(string.format("t=%4.1f s  base joint %6.1f deg", t, math.deg(q[1])))
    rr.sleep(0.25)
end

-- jog_joint drives joints at a velocity (rad/s) for a time (s)
c:callFunction("jog_joint", vec({ 0, 0, 0, 0, 0, 0.8 }), 1.5, true)
c:callFunction("jog_joint", vec({ 0, 0, 0, 0, 0, -0.8 }), 1.5, true)

-- Return to the start
c:callFunction("jog_freespace", start, max_vel, true)
c:setProperty("command_mode", "halt")
c:close()
print("Done")
