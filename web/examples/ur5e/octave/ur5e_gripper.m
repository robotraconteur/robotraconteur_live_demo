% Vacuum gripper (com.robotraconteur.robotics.tool.Tool)
% ======================================================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% The gripper is a separate Robot Raconteur service: a standard "Tool".
% close() turns the suction on and open() turns it off. The suction cup picks
% a block when it touches the block's top face.
%
% The joint angles below put the suction cup above, on and next to the green
% block. They were computed with inverse kinematics (the Python version of this
% example shows how, with general_robotics_toolbox).

robot = RobotRaconteur.ConnectService('rr+tcp://localhost:52511?service=robot');
gripper = RobotRaconteur.ConnectService('rr+tcp://localhost:52521?service=gripper');

tool_const = RobotRaconteur.GetConstants(gripper, 'com.robotraconteur.robotics.tool');
tool_flags = tool_const.ToolStateFlags;
robot_const = RobotRaconteur.GetConstants(robot, 'com.robotraconteur.robotics.robot');
mode = robot_const.RobotCommandMode;

device_info = gripper.device_info;
tool_info = gripper.tool_info;
printf('Gripper: %s\n', device_info.user_description);
% tcp is the tool center point (the cup face) relative to the flange: a Transform,
% 7 numbers in Octave (rotation quaternion w, x, y, z, then translation x, y, z)
printf('TCP offset from the flange (m): %s\n', mat2str(tool_info.tcp(5:7)', 3));

function move(robot, q_deg, speed)
    robot.jog_freespace(deg2rad(q_deg(:)), ones(6, 1) * speed, true);
end

function s = gripper_state(gripper, tool_flags)
    pause(0.3);  % the tool_state wire updates 10 times per second: wait for a fresh value
    st = gripper.tool_state.PeekInValue();
    names = {};
    for n = {'opened', 'closed', 'gripping', 'missed'}
        if bitand(double(st.tool_state_flags), tool_flags.(n{1}))
            names{end + 1} = n{1};
        end
    end
    s = strjoin(names, ', ');
end

robot.command_mode = int32(mode.halt);
robot.command_mode = int32(mode.jog);

% The green block: 5 cm cube on the table at x=0.62, y=0.12 (robot base frame)
move(robot, [-1.23, -66.38, 94.07, -117.70, -90, -91.23], 1);    % 10 cm above the block
move(robot, [-1.23, -58.73, 99.51, -130.78, -90, -91.23], 0.5);  % touch the top face
gripper.close();                                                 % suction on
printf('Gripper: %s\n', gripper_state(gripper, tool_flags));

move(robot, [-1.23, -69.15, 90.08, -110.93, -90, -91.23], 1);    % lift
move(robot, [-23.46, -92.93, 118.18, -115.26, -90, -113.46], 1); % carry
move(robot, [-23.46, -77.72, 129.51, -141.79, -90, -113.46], 0.5);
gripper.open();                                                  % suction off: the block drops
printf('Gripper: %s\n', gripper_state(gripper, tool_flags));
move(robot, [-23.46, -92.93, 118.18, -115.26, -90, -113.46], 1);

robot.command_mode = int32(mode.halt);
disp('Done. Use ''Reset scene'' in the panel to put the blocks back.');
