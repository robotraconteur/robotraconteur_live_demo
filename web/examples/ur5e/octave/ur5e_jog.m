% Jog the UR5e (jog_freespace and jog_joint)
% ==========================================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% "jog" mode is for interactive motion: each call starts a new move, and a new
% call replaces the previous one. The jog buttons in the panel use jog_joint.

c = RobotRaconteur.ConnectService('rr+tcp://localhost:52511?service=robot');
robot_const = RobotRaconteur.GetConstants(c, 'com.robotraconteur.robotics.robot');
mode = robot_const.RobotCommandMode;

c.command_mode = int32(mode.halt);
c.command_mode = int32(mode.jog);

state = c.robot_state.PeekInValue();
start = state.joint_position;

% Follow a sine wave on the base joint for 8 seconds, without waiting for each move
t0 = tic;
while toc(t0) < 8
    t = toc(t0);
    target = start + 0.4 * [1; 0; 0; 0; 0; 0] * sin(2 * pi * t / 4);
    c.jog_freespace(target, ones(6, 1), false);
    state = c.robot_state.PeekInValue();
    printf('t=%4.1f s  base joint %6.1f deg\n', t, rad2deg(state.joint_position(1)));
    pause(0.25);
end

% jog_joint drives joints at a velocity (rad/s) for a time (s)
c.jog_joint([0; 0; 0; 0; 0; 0.8], 1.5, true);
c.jog_joint([0; 0; 0; 0; 0; -0.8], 1.5, true);

% Return to the start
c.jog_freespace(start, ones(6, 1), true);
c.command_mode = int32(mode.halt);
RobotRaconteur.DisconnectService(c);
disp('Done');
