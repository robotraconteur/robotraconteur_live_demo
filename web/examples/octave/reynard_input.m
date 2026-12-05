% Interactive Reynard in Octave
% =============================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% input() reads a line from the Input box below the output.
% Type a command and press Enter. An empty line ends the program.
%
% Commands:
%   say <text>         Reynard says the text
%   go <x> <y>         move Reynard to x, y (meters, about -1 to 1)
%   color <r> <g> <b>  change the color (0 to 1)

c = RobotRaconteur.ConnectService('rr+tcp://localhost:29200?service=reynard');

while true
    line = strtrim(input('Command: ', 's'));
    if isempty(line)
        break;
    end
    [cmd, args] = strtok(line);
    args = strtrim(args);
    try
        switch cmd
            case 'say'
                c.say(args);
            case 'go'
                xy = str2num(args);
                c.teleport(xy(1), xy(2));
            case 'color'
                c.color = str2num(args)';
            otherwise
                printf('Unknown command: %s\n', cmd);
                continue;
        end
        disp('OK');
    catch err
        printf('Error: %s\n', err.message);
    end
end

disp('Bye!');
