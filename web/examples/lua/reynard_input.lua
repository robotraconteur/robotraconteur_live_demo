-- Interactive Reynard in Lua
-- ==========================
--
-- io.read() reads a line from the Input box below the output.
-- Type a command and press Enter. An empty line ends the program.
--
-- Commands:
--   say <text>         Reynard says the text
--   go <x> <y>         move Reynard to x, y (meters, about -1 to 1)
--   color <r> <g> <b>  change the color (0 to 1)

local rr = require("robotraconteur")

local c = rr.connectService("rr+tcp://localhost:29200?service=reynard")

local function numbers(s)
    local t = {}
    for v in s:gmatch("%S+") do t[#t + 1] = assert(tonumber(v), "not a number: " .. v) end
    return t
end

while true do
    io.write("Command: ")
    io.flush()
    local line = io.read("l")
    if line == nil or line:match("^%s*$") then break end
    local cmd, args = line:match("^%s*(%S+)%s*(.-)%s*$")
    local ok, err = pcall(function()
        if cmd == "say" then
            c:callFunction("say", args)
        elseif cmd == "go" then
            local xy = numbers(args)
            c:callFunction("teleport", xy[1], xy[2])
        elseif cmd == "color" then
            c:setProperty("color", numbers(args))
        else
            error("Unknown command: " .. cmd, 0)
        end
    end)
    print(ok and "OK" or ("Error: " .. tostring(err)))
end

c:close()
print("Bye!")
