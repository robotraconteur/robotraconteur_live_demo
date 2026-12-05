-- Stream joint commands (position_command wire)
-- =============================================
--
-- In "position_command" mode the client streams a joint command for every
-- update, like a real-time controller. Each command carries:
--   seqno        increasing command counter
--   state_seqno  seqno of the latest robot_state: the driver ignores stale
--                commands (a safety check if the client falls behind)
--
-- The emulated computer is slow, so this loop runs at about 10 Hz instead of
-- the usual 100 Hz or more.

local rr = require("robotraconteur")

local function deg3(q)
    return string.format("[%.0f %.0f %.0f]", math.deg(q[1]), math.deg(q[2]), math.deg(q[3]))
end

local c = rr.connectService("rr+tcp://localhost:52511?service=robot")

c:setProperty("command_mode", "halt")
c:setProperty("command_mode", "position_command")

-- Connect the wires: commands out, state in
local cmd_w = c:connectWire("position_command")
local state_w = c:connectWire("robot_state")
while not state_w:inValueValid() do rr.sleep(0.05) end

local seqno = 1
local q0 = state_w:getInValue().joint_position
local t0 = rr.time()
while rr.time() - t0 < 8 do
    local t = rr.time() - t0
    local state = state_w:getInValue()
    seqno = seqno + 1
    local cmd = c:newStructure("com.robotraconteur.robotics.robot.RobotJointCommand")
    cmd.seqno = seqno
    cmd.state_seqno = state.seqno
    -- Circle-ish motion with the shoulder and elbow
    local q = q0:copy()
    q[1] = q0[1] + 0.3 * math.sin(t)
    q[2] = q0[2] + 0.2 * math.sin(t)
    q[3] = q0[3] + 0.2 * math.cos(t) - 0.2
    cmd.command = q
    cmd_w:setOutValue(cmd)
    if seqno % 10 == 0 then
        print(string.format("t=%4.1f s  commanded %s  actual %s", t, deg3(q), deg3(state.joint_position)))
    end
    rr.sleep(0.1)
end

cmd_w:close()
state_w:close()
c:setProperty("command_mode", "halt")
c:close()
print("Done")
