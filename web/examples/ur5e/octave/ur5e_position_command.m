% Stream joint commands (position_command wire)
% =============================================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% In "position_command" mode the client streams a joint command for every
% update, like a real-time controller. Each command carries:
%   seqno        increasing command counter
%   state_seqno  seqno of the latest robot_state: the driver ignores stale
%                commands (a safety check if the client falls behind)
%
% The emulated computer is slow, so this loop runs at about 10 Hz instead of
% the usual 100 Hz or more.

c = RobotRaconteur.ConnectService('rr+tcp://localhost:52511?service=robot');
robot_const = RobotRaconteur.GetConstants(c, 'com.robotraconteur.robotics.robot');
mode = robot_const.RobotCommandMode;

c.command_mode = int32(mode.halt);
c.command_mode = int32(mode.position_command);

% Connect the wires: commands out, state in
cmd_w = c.position_command.Connect();
state_w = c.robot_state.Connect();
state_w.WaitInValueValid(5);

seqno = 1;
state = state_w.InValue;   % one step at a time: state_w.InValue.joint_position does not work
q0 = state.joint_position;
t0 = tic;
while toc(t0) < 8
    t = toc(t0);
    state = state_w.InValue;
    seqno = seqno + 1;
    cmd = RobotRaconteur.CreateStructure(c, 'com.robotraconteur.robotics.robot.RobotJointCommand');
    cmd.seqno = uint64(seqno);
    cmd.state_seqno = state.seqno;
    % Circle-ish motion with the shoulder and elbow
    cmd.command = q0 + [0.3 * sin(t); 0.2 * sin(t); 0.2 * cos(t) - 0.2; 0; 0; 0];
    cmd_w.OutValue = cmd;
    if mod(seqno, 10) == 0
        printf('t=%4.1f s  commanded %s  actual %s\n', t, mat2str(round(rad2deg(cmd.command(1:3)')), 4), ...
               mat2str(round(rad2deg(state.joint_position(1:3)')), 4));
    end
    pause(0.1);
end

cmd_w.Close();
state_w.Close();
c.command_mode = int32(mode.halt);
RobotRaconteur.DisconnectService(c);
disp('Done');
