% Joint trajectories (execute_trajectory)
% =======================================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% In "trajectory" mode the driver follows a JointTrajectory: a list of
% waypoints with joint positions and times. execute_trajectory returns a
% *generator*: call TryNext() to follow the progress until the motion is done.
% Trajectories sent while one is running are queued.

c = RobotRaconteur.ConnectService('rr+tcp://localhost:52511?service=robot');
info = c.robot_info;
joint_names = cellfun(@(j) j.joint_identifier.name, info.joint_info, 'UniformOutput', false);

robot_const = RobotRaconteur.GetConstants(c, 'com.robotraconteur.robotics.robot');
mode = robot_const.RobotCommandMode;

c.command_mode = int32(mode.halt);
c.command_mode = int32(mode.trajectory);

% Waypoints every 50 ms between the given points (waypoints must be under 100 ms apart).
% Robot Raconteur lists are column cell arrays in Octave.
function traj = make_trajectory(c, joint_names, joint_positions, times)
    waypoints = {};
    for i = 1:numel(times) - 1
        n = max(1, ceil((times(i + 1) - times(i)) / 0.05));
        for k = 0:n - 1
            s = k / n;
            wp = RobotRaconteur.CreateStructure(c, 'com.robotraconteur.robotics.trajectory.JointTrajectoryWaypoint');
            wp.joint_position = (1 - s) * joint_positions(:, i) + s * joint_positions(:, i + 1);
            wp.time_from_start = times(i) + s * (times(i + 1) - times(i));
            waypoints{end + 1, 1} = wp;
        end
    end
    wp = RobotRaconteur.CreateStructure(c, 'com.robotraconteur.robotics.trajectory.JointTrajectoryWaypoint');
    wp.joint_position = joint_positions(:, end);
    wp.time_from_start = times(end);
    waypoints{end + 1, 1} = wp;
    traj = RobotRaconteur.CreateStructure(c, 'com.robotraconteur.robotics.trajectory.JointTrajectory');
    traj.joint_names = joint_names(:);
    traj.waypoints = waypoints;
end

state = c.robot_state.PeekInValue();
q_start = state.joint_position;
q_a = deg2rad([40; -70; 100; -120; -90; 0]);
q_b = deg2rad([-40; -110; 120; -100; -90; 45]);

traj = make_trajectory(c, joint_names, [q_start, q_a, q_b, q_start], [0, 2, 4, 6]);
printf('Trajectory with %d waypoints\n', numel(traj.waypoints));

c.speed_ratio = 1.0;
gen = c.execute_trajectory(traj);
t0 = tic;
while true
    r = gen.TryNext();   % {true, status}, or {false, []} when the trajectory is done
    if ~r{1}
        break;
    end
    status = r{2};
    printf('%4.1f s: trajectory time %.2f s, waypoint %d of %d\n', toc(t0), ...
           status.trajectory_time, status.current_waypoint, numel(traj.waypoints));
end

% speed_ratio scales the speed: 0.5 is half speed
c.speed_ratio = 2.0;
disp('Again at double speed');
gen = c.execute_trajectory(traj);
t0 = tic;
while true
    r = gen.TryNext();
    if ~r{1}
        break;
    end
end
printf('Done in %.1f s\n', toc(t0));
c.speed_ratio = 1.0;
c.command_mode = int32(mode.halt);
RobotRaconteur.DisconnectService(c);
