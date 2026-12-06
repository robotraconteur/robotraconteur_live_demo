-- Reynard the Robot with Robot Raconteur in Lua
-- ==============================================
--
-- This Lua program runs inside a small Linux virtual machine in your browser.
-- Nothing is installed on your computer and no server runs your code.
-- Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
--
-- This demo uses software emulation and is not reflective of real world
-- Robot Raconteur performance.
--
-- The Reynard the Robot simulation and its Robot Raconteur service also run
-- inside the virtual machine. The panel on the right shows the robot.

local rr = require("robotraconteur")

-- Connect to Reynard. Robot Raconteur uses URLs to find services.
-- Calls block until the service answers: no callbacks or coroutines needed.
local c = rr.connectService("rr+tcp://localhost:29200?service=reynard")

-- Say something. Look for the message in the Reynard panel.
c:callFunction("say", "Hello from Lua in the browser!")

-- Move the robot. Positions are in meters.
c:callFunction("teleport", 0.1, -0.2)
rr.sleep(0.5)
local pos = c:getProperty("robot_position")
print(string.format("Robot position: (%.3f, %.3f)", pos[1], pos[2]))

-- Move the arm. Joint angles are in radians.
c:callFunction("setf_arm_position", math.rad(100), math.rad(-30), math.rad(-70))
rr.sleep(0.5)
local arm = c:callFunction("getf_arm_position")
print(string.format("Arm angles (degrees): %.1f %.1f %.1f",
    math.deg(arm[1]), math.deg(arm[2]), math.deg(arm[3])))

-- Read the latest robot state streamed over a "wire".
local state = c:peekWireInValue("state")
print(string.format("State: position (%.3f, %.3f)", state.robot_position[1], state.robot_position[2]))

-- Drive the robot with a velocity command and watch the state change.
-- drive_robot(vel_x, vel_y, timeout, wait): with wait=false it returns immediately.
c:callFunction("drive_robot", 0.05, 0.0, 2.0, false)
for i = 1, 5 do
    state = c:peekWireInValue("state")
    print(string.format("t=%.2f x=%.3f", state.time, state.robot_position[1]))
    rr.sleep(0.5)
end

-- Change Reynard's color (red, green, blue between 0 and 1).
c:setProperty("color", { 0.2, 0.5, 0.9 })

c:close()
print("Done! Try the other examples in the file menu at the top.")
