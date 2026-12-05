// Pre-started Node.js process for guest/rr_lang_runner.py (installed next to node_modules in /opt/rrsandbox/node): loads the Robot Raconteur packages, then waits for one
// line on standard input, the path of the program to run, and imports it. Node.js takes tens of seconds to start on
// the emulated CPU, so the runner keeps one of these ready.
import "robotraconteur";
import "robotraconteur-node";
import fs from "node:fs";
import { pathToFileURL } from "node:url";

console.log("__RR_LANG_READY__");
// Read the path one byte at a time, so the program's own input stays unread
const buf = Buffer.alloc(1);
let path = "";
for (;;) {
    let n;
    try {
        n = fs.readSync(0, buf, 0, 1, null);
    } catch (e) {
        if (e.code === "EAGAIN") continue;
        throw e;
    }
    if (n === 0) process.exit(0);
    if (buf[0] === 10) break;
    path += buf.toString("latin1");
}
process.argv[1] = path;
await import(pathToFileURL(path).href);
