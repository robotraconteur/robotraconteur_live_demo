-- Robot Raconteur events and callbacks in Lua
-- ===========================================
--
-- Robot Raconteur services can send events to clients. Reynard sends the
-- "new_message" event when someone types in the Talk box of the Reynard panel.
--
-- Click "Run", then type a message in the Talk box on the right.
-- Lua runs one thing at a time: listeners run while the program waits in
-- rr.sleep() or in a call to the service. Click "Stop" when you are done.

local rr = require("robotraconteur")

local c = rr.connectService("rr+tcp://localhost:29200?service=reynard")

c:addEventListener("new_message", function(msg)
    print("Reynard received: " .. msg)
    -- Answer back. Calling the service from a listener is fine.
    c:callFunction("say", "You said: " .. msg)
end)

print("Type a message in Reynard's Talk box. Click Stop to end.")
c:callFunction("say", "Talk to me!")

-- Keep the program running so events can arrive
while true do
    rr.sleep(0.5)
end
