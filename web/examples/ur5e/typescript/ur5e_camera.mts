// Camera (com.robotraconteur.imaging.Camera)
// ==========================================
//
// Note: starting Node.js takes 10 to 60 seconds in this demo. The wait is caused by the
// browser setup (a whole Linux virtual machine with an emulated CPU), not by
// Node.js or Robot Raconteur: on a normal computer this program starts in about a second.
//
// capture_frame() returns a standard Image structure: image_info (width,
// height, encoding, ...) and the pixel data.
//
// The camera hangs above the table looking down. Its images are rendered by the
// 3D view in the panel, so keep the panel open.

import { RobotRaconteurNode, getConstants } from "robotraconteur";
import { TcpTransport } from "robotraconteur-node";

const node = new RobotRaconteurNode();
node.registerTransport(new TcpTransport(node));
const cam = await node.connectService("rr+tcp://localhost:59823?service=camera");
console.log("Camera:", ((await cam.getProperty("device_info")) as any).user_description);

// Intrinsic matrix K (pixels) from camera_info: a multidimensional array, { dims, array }
// with the numbers stored column by column
const K = ((await cam.getProperty("camera_info")) as any).calibration.K;
console.log("K =");
for (let row = 0; row < 3; row++) {
    console.log("  " + [0, 1, 2].map((col) => K.array[col * 3 + row].toFixed(1).padStart(7)).join(" "));
}

const frame: any = await cam.callFunction("capture_frame");
const info = frame.image_info;
const encodings = getConstants(cam, "com.robotraconteur.image").ImageEncoding;
console.log(`Image: ${info.width} x ${info.height}, encoding ${info.encoding} (rgb888 = ${encodings.rgb888}), ` +
    `${frame.data.length} bytes`);

// The data (a Uint8Array) is one byte per color, row after row. Find the red
// block: pixels much redder than green and blue.
const data: Uint8Array = frame.data;
let count = 0, sumCol = 0, sumRow = 0;
for (let row = 0; row < info.height; row++) {
    for (let col = 0; col < info.width; col++) {
        const i = (row * info.width + col) * 3;
        const [r, g, b] = [data[i], data[i + 1], data[i + 2]];
        if (r > 150 && r - g > 70 && r - b > 70) {
            count++;
            sumCol += col;
            sumRow += row;
        }
    }
}
console.log(`Red pixels: ${count}, centered at column ${(sumCol / count).toFixed(0)}, row ${(sumRow / count).toFixed(0)}`);

// capture_frame_compressed() returns the JPEG file instead: much less data
const jpeg: any = await cam.callFunction("capture_frame_compressed");
console.log("Compressed:", jpeg.data.length, "bytes");
await node.shutdown();
