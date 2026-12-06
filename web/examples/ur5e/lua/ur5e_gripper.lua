-- Vacuum gripper (com.robotraconteur.robotics.tool.Tool)
-- ======================================================
--
-- The gripper is a separate Robot Raconteur service: a standard "Tool".
-- close() turns the suction on and open() turns it off. The suction cup picks
-- a block when it touches the block's top face.
--
-- The joint angles below put the suction cup above, on and next to the green
-- block. They were computed with inverse kinematics (the Python version of this
-- example shows how, with general_robotics_toolbox).

local rr = require("robotraconteur")

local robot = rr.connectService("rr+tcp://localhost:52511?service=robot")
local gripper = rr.connectService("rr+tcp://localhost:52521?service=gripper")

local tool_flags = gripper:getConstants("com.robotraconteur.robotics.tool").ToolStateFlags

print("Gripper: " .. gripper:getProperty("device_info").user_description)
-- tcp is the tool center point (the cup face) relative to the flange: a
-- com.robotraconteur.geometry.Transform with a rotation and a translation
local tcp = gripper:getProperty("tool_info").tcp.translation
print(string.format("TCP offset from the flange (m): %.3f %.3f %.3f", tcp.x, tcp.y, tcp.z))

local function move(q_deg, speed)
    local q, v = rr.array("double", 6), rr.array("double", 6)
    for i = 1, 6 do q[i] = math.rad(q_deg[i]); v[i] = speed end
    robot:callFunction("jog_freespace", q, v, true)
end

local function gripper_state()
    rr.sleep(0.3)  -- the tool_state wire updates 10 times per second: wait for a fresh value
    local f = gripper:peekWireInValue("tool_state").tool_state_flags
    local names = {}
    for _, n in ipairs({ "opened", "closed", "gripping", "missed" }) do
        if f & tool_flags[n] ~= 0 then names[#names + 1] = n end
    end
    return table.concat(names, ", ")
end

robot:setProperty("command_mode", "halt")
robot:setProperty("command_mode", "jog")

-- The green block: 5 cm cube on the table at x=0.62, y=0.12 (robot base frame)
move({ -1.23, -66.38, 94.07, -117.70, -90, -91.23 }, 1)    -- 10 cm above the block
move({ -1.23, -58.73, 99.51, -130.78, -90, -91.23 }, 0.5)  -- touch the top face
gripper:callFunction("close")                              -- suction on
print("Gripper: " .. gripper_state())

move({ -1.23, -69.15, 90.08, -110.93, -90, -91.23 }, 1)    -- lift
move({ -23.46, -92.93, 118.18, -115.26, -90, -113.46 }, 1) -- carry
move({ -23.46, -77.72, 129.51, -141.79, -90, -113.46 }, 0.5)
gripper:callFunction("open")                               -- suction off: the block drops
print("Gripper: " .. gripper_state())
move({ -23.46, -92.93, 118.18, -115.26, -90, -113.46 }, 1)

robot:setProperty("command_mode", "halt")
robot:close()
gripper:close()
print("Done. Use 'Reset scene' in the panel to put the blocks back.")
