// Interactive Reynard in TypeScript
// =================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// readline reads lines from the Input box below the output.
// Type a command and press Enter. An empty line ends the program.
//
// Commands:
//   say <text>         Reynard says the text
//   go <x> <y>         move Reynard to x, y (meters, about -1 to 1)
//   color <r> <g> <b>  change the color (0 to 1)

import { createInterface } from "node:readline/promises";
import { RobotRaconteurNode } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));
const c = await node.connectService("rr+tcp://localhost:29200?service=reynard");

const rl = createInterface({ input: process.stdin, output: process.stdout, terminal: false });

function numbers(text: string): number[] {
    return text.split(/\s+/).filter((v) => v).map((v) => {
        const n = Number(v);
        if (Number.isNaN(n)) throw new Error(`not a number: ${v}`);
        return n;
    });
}

while (true) {
    const line = (await rl.question("Command: ")).trim();
    if (!line) break;
    const [cmd, ...rest] = line.split(/\s+/);
    const args = rest.join(" ");
    try {
        if (cmd === "say") {
            await c.callFunction("say", [args]);
        } else if (cmd === "go") {
            const [x, y] = numbers(args);
            await c.callFunction("teleport", [x, y]);
        } else if (cmd === "color") {
            await c.setProperty("color", numbers(args));
        } else {
            console.log(`Unknown command: ${cmd}`);
            continue;
        }
        console.log("OK");
    } catch (e) {
        console.log(`Error: ${(e as Error).message}`);
    }
}

rl.close();
await node.shutdown();
console.log("Bye!");
