-- Joint trajectories (execute_trajectory)
-- =======================================
--
-- In "trajectory" mode the driver follows a JointTrajectory: a list of
-- waypoints with joint positions and times. execute_trajectory returns a
-- *generator*: call tryNext() to follow the progress until the motion is done.
-- Trajectories sent while one is running are queued.

local rr = require("robotraconteur")

local c = rr.connectService("rr+tcp://localhost:52511?service=robot")
local joint_names = {}
for i, j in ipairs(c:getProperty("robot_info").joint_info) do joint_names[i] = j.joint_identifier.name end

c:setProperty("command_mode", "halt")
c:setProperty("command_mode", "trajectory")

local function rad(t)
    local a = rr.array("double", #t)
    for i, v in ipairs(t) do a[i] = math.rad(v) end
    return a
end

-- Waypoints every 50 ms between the given points (waypoints must be under 100 ms apart)
local function make_trajectory(joint_positions, times)
    local waypoints = {}
    local function add(q, t)
        local wp = c:newStructure("com.robotraconteur.robotics.trajectory.JointTrajectoryWaypoint")
        wp.joint_position = q
        wp.time_from_start = t
        waypoints[#waypoints + 1] = wp
    end
    for i = 1, #times - 1 do
        local n = math.max(1, math.ceil((times[i + 1] - times[i]) / 0.05))
        for k = 0, n - 1 do
            local s = k / n
            local q = rr.array("double", 6)
            for j = 1, 6 do q[j] = (1 - s) * joint_positions[i][j] + s * joint_positions[i + 1][j] end
            add(q, times[i] + s * (times[i + 1] - times[i]))
        end
    end
    add(joint_positions[#joint_positions], times[#times])
    local traj = c:newStructure("com.robotraconteur.robotics.trajectory.JointTrajectory")
    traj.joint_names = joint_names
    traj.waypoints = waypoints
    return traj, #waypoints
end

local q_start = c:peekWireInValue("robot_state").joint_position
local q_a = rad({ 40, -70, 100, -120, -90, 0 })
local q_b = rad({ -40, -110, 120, -100, -90, 45 })

local traj, count = make_trajectory({ q_start, q_a, q_b, q_start }, { 0, 2, 4, 6 })
print("Trajectory with " .. count .. " waypoints")

c:setProperty("speed_ratio", 1.0)
local gen = c:callGenerator("execute_trajectory", traj)
local t0 = rr.time()
while true do
    local res, status = gen:tryNext()
    if not res then break end   -- the generator is closed when the trajectory is done
    print(string.format("%4.1f s: trajectory time %.2f s, waypoint %d of %d", rr.time() - t0,
        status.trajectory_time, status.current_waypoint, count))
end

-- speed_ratio scales the speed: 0.5 is half speed
c:setProperty("speed_ratio", 2.0)
print("Again at double speed")
gen = c:callGenerator("execute_trajectory", traj)
t0 = rr.time()
while gen:tryNext() do end
print(string.format("Done in %.1f s", rr.time() - t0))
c:setProperty("speed_ratio", 1.0)
c:setProperty("command_mode", "halt")
c:close()
