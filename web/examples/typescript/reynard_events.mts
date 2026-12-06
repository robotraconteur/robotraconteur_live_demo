// Robot Raconteur events and callbacks in TypeScript
// ==================================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// Robot Raconteur services can send events to clients. Reynard sends the
// "new_message" event when someone types in the Talk box of the Reynard panel.
//
// Click "Run", then type a message in the Talk box on the right.
// Event listeners run whenever a message arrives, between the program's "await"s.
// Click "Stop" when you are done.

import { RobotRaconteurNode } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));

const c = await node.connectService("rr+tcp://localhost:29200?service=reynard");

c.addEventListener("new_message", async (msg: string) => {
    console.log(`Reynard received: ${msg}`);
    // Answer back. Calling the service from a listener is fine.
    await c.callFunction("say", [`You said: ${msg}`]);
});

console.log("Type a message in Reynard's Talk box. Click Stop to end.");
await c.callFunction("say", ["Talk to me!"]);

// The open connection keeps the program running until Stop
