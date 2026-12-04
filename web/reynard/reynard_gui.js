// Reynard the Robot GUI for the browser sandbox.
// Adapted from reynard_the_robot/web_static/app.js (Apache 2.0). Instead of socket.io to the Reynard web server,
// events arrive over a BroadcastChannel from the page that runs the v86 sandbox (see rrsandbox/bridge.js).

"use strict";

const REYNARD_CHANNEL = "rrsandbox-reynard";

class SandboxSocket {
    constructor() {
        this.handlers = {};
        this.bc = new BroadcastChannel(REYNARD_CHANNEL);
        this.bc.onmessage = (ev) => {
            const msg = ev.data;
            if (!msg || !msg.event) return;
            const hs = this.handlers[msg.event];
            if (hs) for (const h of hs) h(msg.data);
        };
    }
    on(event, h) {
        (this.handlers[event] = this.handlers[event] || []).push(h);
    }
    emit(event, data) {
        this.bc.postMessage({ event, data });
    }
}

const socket = new SandboxSocket();

const reynard_kinematics = {
    body_offset: new paper.Point(0, 70),
    bounds: new paper.Rectangle(0, 0, 2000, 1000),
    p0: new paper.Point(0, -95),
    p1: new paper.Point(170, 0),
    p1_c: new paper.Point(85, 0),
    p2: new paper.Point(170, 0),
    p2_c: new paper.Point(85, 0),
    p3: new paper.Point(60, 0),
    p3_c: new paper.Point(35, 0),
    q1_bounds: [-10, 180],
    q2_bounds: [-140, 140],
    q3_bounds: [-175, 175]
};

function clamp(v, lo, hi) {
    return Math.min(Math.max(v, lo), hi);
}

class ReynardRobot {
    constructor() {
        this.reynard_output = document.getElementById("reynard-output");
        this.reynard_talk_input = document.getElementById("reynard-talk-input");
        document.getElementById("reynard-send-submit").addEventListener("click", () => this.send());
        this.reynard_talk_input.addEventListener("keydown", (e) => {
            if (e.key === "Enter") this.send();
        });
        this.canvas = document.getElementById("reynard-canvas");
        paper.setup(this.canvas);
        paper.view.zoom = 0.4;
    }

    send() {
        const send_text = this.reynard_talk_input.value;
        socket.emit("new_message", send_text);
        this.reynard_talk_input.value = "";
    }

    async loadReynard() {
        const reynard_group = new paper.Group();
        const reynard_body = await loadSVGImage(reynard_group, "reynard_body.svg");
        const reynard_link1 = await loadSVGImage(reynard_group, "reynard_arm_link.svg");
        const reynard_tool = await loadSVGImage(reynard_group, "reynard_tool.svg");
        const reynard_link2 = await loadSVGImage(reynard_group, "reynard_arm_link.svg");

        setLinkPosition(reynard_body, reynard_link1, reynard_kinematics.p0, reynard_kinematics.p1_c, -5);
        setLinkPosition(reynard_link1, reynard_link2, reynard_kinematics.p1_c, reynard_kinematics.p2_c, -10);
        setLinkPosition(reynard_link2, reynard_tool, reynard_kinematics.p2_c, reynard_kinematics.p3_c, 15);

        setBodyPosition(reynard_group, reynard_body, paper.view.center.subtract(reynard_kinematics.body_offset));

        this.reynard_group = reynard_group;
        this.reynard_body = reynard_body;
        this.reynard_link1 = reynard_link1;
        this.reynard_tool = reynard_tool;
        this.reynard_link2 = reynard_link2;

        socket.on("teleport", (data) => this.teleport(data.x, data.y));
        socket.on("arm", (data) => this.arm(data.q1, data.q2, data.q3));
        socket.on("update", (data) => {
            if (data.x !== undefined) this.teleport(data.x, data.y);
            if (data.q1 !== undefined) this.arm(data.q1, data.q2, data.q3);
        });
        socket.on("say", (text) => {
            const div = document.createElement("div");
            div.className = "output-line";
            div.textContent = text;
            this.reynard_output.appendChild(div);
        });
        socket.on("color", (color) => this.changeColor(color.r, color.g, color.b));
        socket.on("sandbox_ready", () => {
            const s = document.getElementById("sandbox-status");
            s.textContent = "Connected to robot sandbox";
            s.className = "ready";
        });
        // Ask the sandbox page for the current state
        socket.emit("hello", null);
    }

    teleport(x, y) {
        const b = reynard_kinematics.bounds;
        x = clamp(x, b.x - b.width / 2, b.x + b.width / 2);
        y = clamp(y, b.y - b.height / 2, b.y + b.height / 2);
        const body_pos = paper.view.center.subtract(reynard_kinematics.body_offset).add(new paper.Point(x, -y));
        setBodyPosition(this.reynard_group, this.reynard_body, body_pos);
    }

    arm(q1, q2, q3) {
        q1 = clamp(q1, ...reynard_kinematics.q1_bounds);
        q2 = clamp(q2, ...reynard_kinematics.q2_bounds);
        q3 = clamp(q3, ...reynard_kinematics.q3_bounds);
        setLinkPosition(this.reynard_body, this.reynard_link1, reynard_kinematics.p0, reynard_kinematics.p1_c, -q1);
        setLinkPosition(this.reynard_link1, this.reynard_link2, reynard_kinematics.p1_c, reynard_kinematics.p2_c, -q2);
        setLinkPosition(this.reynard_link2, this.reynard_tool, reynard_kinematics.p2_c, reynard_kinematics.p3_c, -q3);
    }

    changeColor(r, g, b) {
        const color = new paper.Color(r, g, b);
        const path12 = findChildByName(this.reynard_body, "path1-2");
        if (path12) path12.fillColor = color;
        const path13 = findChildByName(this.reynard_body, "path1");
        if (path13) path13.fillColor = color;
    }
}

function loadSVGImage(group, url, position) {
    return new Promise((resolve) => {
        group.importSVG(url, {
            insert: true,
            onLoad: (item) => {
                item.applyMatrix = false;
                if (position) item.position = new paper.Point(position);
                resolve(item);
            }
        });
    });
}

function setLinkPosition(parent, item, p1, p2, q) {
    const q_n = q + parent.rotation;
    item.position = parent.position.add(p1.rotate(parent.rotation).add(p2.rotate(q_n)));
    item.rotation = q_n;
}

function setBodyPosition(group, body, p) {
    const offset = group.localToGlobal(body.position).subtract(group.position);
    group.position = p.subtract(offset);
}

function findChildByName(item, name) {
    if (item.name === name) return item;
    if (item.children) {
        for (const child of item.children) {
            const found = findChildByName(child, name);
            if (found) return found;
        }
    }
    return null;
}

window.addEventListener("load", async () => {
    window.reynard = new ReynardRobot();
    await window.reynard.loadReynard();
});
