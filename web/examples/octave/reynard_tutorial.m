% Reynard the Robot with Robot Raconteur in GNU Octave
% ====================================================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% This Octave program runs inside a small Linux virtual machine in your browser.
% Nothing is installed on your computer and no server runs your code.
% Click "Run" (or press Ctrl+Enter) to run the whole file. Edit it and run it again!
%
% This demo uses software emulation and is not reflective of real world
% Robot Raconteur performance.
%
% The Reynard the Robot simulation and its Robot Raconteur service also run
% inside the virtual machine. The panel on the right shows the robot.
% The Octave API is the same as the Robot Raconteur MATLAB toolbox.

% Connect to Reynard. Robot Raconteur uses URLs to find services.
c = RobotRaconteur.ConnectService('rr+tcp://localhost:29200?service=reynard');

% Say something. Look for the message in the Reynard panel.
c.say('Hello from Octave in the browser!');

% Move the robot. Positions are in meters.
c.teleport(0.1, -0.2);
pause(0.5);
printf('Robot position: %s\n', mat2str(c.robot_position', 3));

% Move the arm. Joint angles are in radians.
c.setf_arm_position(deg2rad(100), deg2rad(-30), deg2rad(-70));
pause(0.5);
printf('Arm angles (degrees): %s\n', mat2str(rad2deg(c.getf_arm_position())', 3));

% Read the latest robot state streamed over a "wire".
state = c.state.PeekInValue();
printf('State: position %s, arm %s\n', mat2str(state.robot_position', 3), mat2str(state.arm_position', 3));

% Drive the robot with a velocity command and watch the state change.
% drive_robot(vel_x, vel_y, timeout, wait): with wait=false it returns immediately.
c.drive_robot(0.05, 0.0, 2.0, false);
for i = 1:5
    state = c.state.PeekInValue();
    printf('t=%.2f x=%.3f\n', state.time, state.robot_position(1));
    pause(0.5);
end

% Change Reynard's color (red, green, blue between 0 and 1).
c.color = [0.2; 0.5; 0.9];

RobotRaconteur.DisconnectService(c);
disp('Done! Try the other examples in the file menu at the top.');
