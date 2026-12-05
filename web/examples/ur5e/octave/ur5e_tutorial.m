% UR5e robot with the Robot Raconteur standard types, in GNU Octave
% ================================================================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% This Octave program runs inside a small Linux virtual machine in your browser.
% Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
%
% A simulated UR5e robot, a vacuum gripper and an overhead camera run in the same
% virtual machine. Their drivers use the Robot Raconteur *standard types*
% (com.robotraconteur.robotics.robot.Robot, ...), so this program would work
% the same way with a real robot that has a Robot Raconteur driver: only the URL
% changes. The panel on the right shows the robot.
% The Octave API is the same as the Robot Raconteur MATLAB toolbox.
%
% This demo uses software emulation and is not reflective of real world
% Robot Raconteur performance.

% Connect to the robot driver
c = RobotRaconteur.ConnectService('rr+tcp://localhost:52511?service=robot');

% robot_info describes the robot: device information, joints and kinematics
info = c.robot_info;
printf('Robot: %s - %s\n', info.device_info.model.name, info.device_info.user_description);
for i = 1:numel(info.joint_info)
    j = info.joint_info{i};
    lim = j.joint_limits;
    printf('  %-20s %7.1f to %6.1f deg, max %.2f rad/s\n', j.joint_identifier.name, ...
           rad2deg(lim.lower), rad2deg(lim.upper), lim.velocity);
end

% Enum constants such as RobotCommandMode come from the service definition
robot_const = RobotRaconteur.GetConstants(c, 'com.robotraconteur.robotics.robot');
mode = robot_const.RobotCommandMode;
flags = robot_const.RobotStateFlags;

% robot_state is a "wire": the driver streams the latest state.
state = c.robot_state.PeekInValue();
printf('Command mode: %d (halt = %d)\n', state.command_mode, mode.halt);
printf('Joint angles (deg): %s\n', mat2str(round(rad2deg(state.joint_position')), 4));
printf('Enabled: %d\n', bitand(double(state.robot_state_flags), flags.enabled) ~= 0);

% To move, select a command mode. Always switch to "halt" first.
c.command_mode = int32(mode.halt);
c.command_mode = int32(mode.jog);

% jog_freespace moves to joint angles (radians, a column vector) with a maximum
% joint speed. The last argument (wait = true) returns when the move is finished.
home = deg2rad([0; -90; 90; -90; -90; 0]);
c.jog_freespace(home + deg2rad([30; 15; -20; 0; 0; 0]), ones(6, 1), true);
c.jog_freespace(home + deg2rad([-30; 0; 0; 30; 0; 90]), ones(6, 1), true);
c.jog_freespace(home, ones(6, 1), true);

% The state also has the pose of the robot flange (tool0) relative to the robot
% base: one com.robotraconteur.geometry.Pose per kinematic chain. Octave gets a
% Pose as 7 numbers: the orientation quaternion (w, x, y, z), then the position
% (x, y, z in meters).
state = c.robot_state.PeekInValue();
pose = state.kin_chain_tcp(:, 1);
printf('Flange position (m): x=%.3f y=%.3f z=%.3f\n', pose(5), pose(6), pose(7));
printf('Flange orientation: w=%.3f x=%.3f y=%.3f z=%.3f\n', pose(1), pose(2), pose(3), pose(4));

% Back to halt
c.command_mode = int32(mode.halt);
RobotRaconteur.DisconnectService(c);
disp('Done! Try the other examples in the file menu at the top.');
