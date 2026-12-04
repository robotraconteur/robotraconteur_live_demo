# Interactive Reynard
# ===================
#
# input() asks you for text in the output area below the editor.
# Type a command and press Enter. An empty line ends the program.
#
# Commands:
#   say <text>       Reynard says the text
#   go <x> <y>       move Reynard to x, y (meters, about -1 to 1)
#   color <r> <g> <b>  change the color (0 to 1)

from RobotRaconteur.Client import *

c = RRN.ConnectService('rr+tcp://localhost:29200?service=reynard')

while True:
    line = input("Command: ").strip()
    if not line:
        break
    cmd, _, args = line.partition(" ")
    try:
        if cmd == "say":
            c.say(args)
        elif cmd == "go":
            x, y = (float(v) for v in args.split())
            c.teleport(x, y)
        elif cmd == "color":
            c.color = [float(v) for v in args.split()]
        else:
            print(f"Unknown command: {cmd}")
            continue
        print("OK")
    except Exception as e:
        print(f"Error: {e}")

print("Bye!")
