% Robot Raconteur events and callbacks in Octave
% ==============================================
%
% Note: starting Octave takes 10 to 60 seconds in this demo. The wait is caused by the
% browser setup (a whole Linux virtual machine with an emulated CPU), not by
% Octave or Robot Raconteur: on a normal computer this program starts in about a second.
%
% Robot Raconteur services can send events to clients. Reynard sends the
% "new_message" event when someone types in the Talk box of the Reynard panel.
%
% Click "Run", then type a message in the Talk box on the right.
% Octave runs one thing at a time, so events wait in a queue until the program
% calls RobotRaconteur.ProcessRequests(). Click "Stop" when you are done.

c = RobotRaconteur.ConnectService('rr+tcp://localhost:29200?service=reynard');

% The callback function. It must be defined before it is used.
function new_message(c, msg)
    printf('Reynard received: %s\n', msg);
    % Answer back. Calling the service from a callback is fine.
    c.say(['You said: ' msg]);
end

% Events are off by default; turn them on and add a listener
RobotRaconteur.EnableEvents(c);
addlistener(c, 'new_message', @(msg) new_message(c, msg));

disp('Type a message in Reynard''s Talk box. Click Stop to end.');
c.say('Talk to me!');

% Keep the program running and handle the queued events
while true
    RobotRaconteur.ProcessRequests();
    pause(0.2);
end
