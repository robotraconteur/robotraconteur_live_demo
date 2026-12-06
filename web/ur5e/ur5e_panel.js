// UR5e work cell panel: draws the simulated cell (ur5e_sim.py) with three.js, renders the overhead camera images
// that the simulation's camera service asks for, and provides jog/teach controls.
//
// Messages go through transport.js: QWebChannel in the mini_training_sim desktop app, or the BroadcastChannel
// "rrsandbox-ur5e" to the page that runs the v86 sandbox. See ur5e_sim.py for the events.

import { TesseractViewer, THREE } from "./tesseract_viewer.js";
import { openTransport } from "./transport.js";

const CHANNEL = "rrsandbox-ur5e";
const JOINTS = ["shoulder_pan_joint", "shoulder_lift_joint", "elbow_joint", "wrist_1_joint", "wrist_2_joint",
    "wrist_3_joint"];
const JOINT_LABELS = ["Base", "Shoulder", "Elbow", "Wrist 1", "Wrist 2", "Wrist 3"];
const LIMITS_DEG = [360, 360, 180, 360, 360, 360];
const HOME_Q = [0, -1.5708, 1.5708, -1.5708, -1.5708, 0];

const $ = (id) => document.getElementById(id);
let transport = null;
const send = (event, data) => transport?.send(data === undefined ? { event } : { event, data });

let cell = null;
let viewer = null;
let gripperLink = null;
let cameraLink = null;
let frustum = null;
let captureRenderer = null;
let captureCamera = null;
const blocks = new Map();   // name -> mesh

// Joint display: interpolate between state messages (the simulation sends 15-30 per second)
let shownQ = HOME_Q.slice();
let fromQ = HOME_Q.slice();
let targetQ = HOME_Q.slice();
let interpStart = 0;
let interpDuration = 1;
let lastStateTime = 0;
let attachedName = null;
let lastState = null;

// ---------------------------------------------------------------------------------------------------------------
// Scene

function poseToObject(obj, position, quaternion) {
    obj.position.set(position[0], position[1], position[2]);
    obj.quaternion.set(quaternion[1], quaternion[2], quaternion[3], quaternion[0]);
}

function updateBlocks(list) {
    for (const b of list) {
        let mesh = blocks.get(b.name);
        if (!mesh) {
            const geom = new THREE.BoxGeometry(b.size, b.size, b.size);
            const mat = new THREE.MeshStandardMaterial({ color: new THREE.Color(...b.color), roughness: 0.9 });
            mesh = new THREE.Mesh(geom, mat);
            mesh.name = b.name;
            const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geom),
                new THREE.LineBasicMaterial({ color: 0x222222 }));
            mesh.add(edges);
            viewer.rootEnv.add(mesh);
            blocks.set(b.name, mesh);
        }
        if (b.name === attachedName) continue;   // moves with the gripper
        if (mesh.parent !== viewer.rootEnv) viewer.rootEnv.attach(mesh);
        poseToObject(mesh, b.position, b.quaternion);
    }
}

function addPlaceTarget() {
    const t = cell.place_target;
    if (!t) return;
    const s = t.size;
    const pts = [[-s / 2, -s / 2], [s / 2, -s / 2], [s / 2, s / 2], [-s / 2, s / 2], [-s / 2, -s / 2]]
        .map(([x, y]) => new THREE.Vector3(t.position[0] + x, t.position[1] + y, 0.001));
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),
        new THREE.LineBasicMaterial({ color: 0x1f6feb }));
    line.name = "place_target";
    viewer.rootEnv.add(line);
}

function setupCameras() {
    const c = cell.camera;
    cameraLink = viewer.findLink("camera_optical");
    // three.js cameras look along -z with y up; the optical frame looks along +z with y down
    captureCamera = new THREE.PerspectiveCamera(c.vertical_fov_deg, c.width / c.height, 0.02, 10);
    captureCamera.rotation.x = Math.PI;
    cameraLink.add(captureCamera);
    const helperCamera = new THREE.PerspectiveCamera(c.vertical_fov_deg, c.width / c.height, 0.05, c.position[2]);
    helperCamera.rotation.x = Math.PI;
    cameraLink.add(helperCamera);
    frustum = new THREE.CameraHelper(helperCamera);
    frustum.visible = $("show-frustum").checked;   // off by default (the checkbox in index.html)
    viewer.scene.add(frustum);
    viewer.beforeRender.push(() => frustum.update());
}

function applyJoints(now) {
    const t = Math.min(1, (now - interpStart) / interpDuration);
    for (let i = 0; i < 6; i++) shownQ[i] = fromQ[i] + (targetQ[i] - fromQ[i]) * t;
    viewer.setJointPositions(JOINTS, shownQ);
}

// ---------------------------------------------------------------------------------------------------------------
// Camera images: rendered from the camera_optical frame with a separate renderer of the camera's resolution

async function renderCameraImage(width, height, quality) {
    if (!captureRenderer) {
        const canvas = document.createElement("canvas");
        captureRenderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
        captureRenderer.outputColorSpace = THREE.SRGBColorSpace;
    }
    if (captureRenderer.domElement.width !== width || captureRenderer.domElement.height !== height) {
        captureRenderer.setPixelRatio(1);
        captureRenderer.setSize(width, height, false);
    }
    captureCamera.aspect = width / height;
    captureCamera.updateProjectionMatrix();
    // Render the latest simulated state, not the interpolated display
    viewer.setJointPositions(JOINTS, targetQ);
    const hidden = [frustum, viewer.grid];
    const vis = hidden.map((o) => o.visible);
    hidden.forEach((o) => { o.visible = false; });
    const bg = viewer.scene.background;
    viewer.scene.background = new THREE.Color("#8a8f96");   // the floor seen around the table
    viewer.scene.updateMatrixWorld(true);
    captureRenderer.render(viewer.scene, captureCamera);
    viewer.scene.background = bg;
    hidden.forEach((o, i) => { o.visible = vis[i]; });
    const blob = await new Promise((resolve) => captureRenderer.domElement.toBlob(resolve, "image/jpeg", quality));
    const dataUrl = await new Promise((resolve) => {
        const r = new FileReader();
        r.onload = () => resolve(r.result);
        r.readAsDataURL(blob);
    });
    $("camera-image").src = dataUrl;
    $("camera-preview").hidden = false;
    $("camera-time").textContent = new Date().toLocaleTimeString();
    return dataUrl.slice(dataUrl.indexOf(",") + 1);
}

let captureQueue = Promise.resolve();
function onCapture(d) {
    // One at a time, in order
    captureQueue = captureQueue.then(async () => {
        try {
            const jpeg = await renderCameraImage(d.width, d.height, d.quality ?? 0.9);
            send("frame", { id: d.id, jpeg });
        } catch (e) {
            console.error("ur5e panel: camera rendering failed", e);
            send("frame_error", { id: d.id, error: String(e) });
        }
    });
}

// ---------------------------------------------------------------------------------------------------------------
// State from the simulation

function onState(s) {
    const now = performance.now();
    lastState = s;
    // Interpolate over the interval between messages
    fromQ = shownQ.slice();
    targetQ = s.q.slice();
    interpStart = now;
    interpDuration = Math.min(250, Math.max(30, now - lastStateTime || 70));
    lastStateTime = now;

    const attached = s.gripper.attached;
    if (attached !== attachedName) {
        const mesh = attached && blocks.get(attached);
        const prev = attachedName && blocks.get(attachedName);
        attachedName = attached;
        if (prev && prev.parent !== viewer.rootEnv) viewer.rootEnv.attach(prev);
        if (mesh && s.blocks) {
            // Place the block where the simulation says, at its joint angles, then let it ride on the gripper
            fromQ = targetQ.slice();
            applyJoints(now);
            const b = s.blocks.find((x) => x.name === attached);
            if (mesh.parent !== viewer.rootEnv) viewer.rootEnv.attach(mesh);
            poseToObject(mesh, b.position, b.quaternion);
            viewer.scene.updateMatrixWorld(true);
            gripperLink.attach(mesh);
        }
    }

    $("mode").textContent = s.mode;
    const en = $("enabled-flag");
    en.textContent = s.enabled ? "" : "disabled";
    en.className = s.enabled ? "" : "off";
    $("tcp").textContent = s.tcp.map((v) => v.toFixed(3)).join(", ");
    $("gripper-state").textContent = s.gripper.closed
        ? (s.gripper.attached ? `on, holding ${s.gripper.attached}` : "on (nothing held)") : "off";
    $("gripper-toggle").textContent = s.gripper.closed ? "Gripper off" : "Gripper on";
    $("enable").textContent = s.enabled ? "Disable" : "Enable";
    updateJogTable(s.q);
}

function updateJogTable(q) {
    for (let i = 0; i < 6; i++) {
        const deg = (q[i] * 180) / Math.PI;
        const row = jogRows[i];
        row.value.textContent = deg.toFixed(1) + "°";
        const frac = (deg + LIMITS_DEG[i]) / (2 * LIMITS_DEG[i]);
        row.marker.style.left = (Math.min(1, Math.max(0, frac)) * 100).toFixed(1) + "%";
    }
}

let noticeTimer = null;
function showNotice(text) {
    const n = $("notice");
    n.textContent = text;
    n.hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { n.hidden = true; }, 5000);
}

// ---------------------------------------------------------------------------------------------------------------
// Controls

const jogRows = [];

function buildJogTable() {
    const tbody = $("jog").querySelector("tbody");
    JOINTS.forEach((name, i) => {
        const tr = document.createElement("tr");
        const mk = (dir, text) => {
            const b = document.createElement("button");
            b.textContent = text;
            b.title = `Jog ${JOINT_LABELS[i]} ${dir < 0 ? "negative" : "positive"}`;
            b.dataset.joint = i;
            b.dataset.dir = dir;
            holdButton(b, () => send("jog", { joint: i, dir }), () => send("jog_stop"));
            return b;
        };
        const tdName = document.createElement("td");
        tdName.className = "name";
        tdName.textContent = JOINT_LABELS[i];
        const tdMinus = document.createElement("td");
        tdMinus.appendChild(mk(-1, "−"));
        const tdBar = document.createElement("td");
        tdBar.className = "bar";
        const track = document.createElement("div");
        track.className = "track";
        const marker = document.createElement("span");
        track.appendChild(marker);
        tdBar.appendChild(track);
        const tdPlus = document.createElement("td");
        tdPlus.appendChild(mk(1, "+"));
        const tdValue = document.createElement("td");
        tdValue.className = "value";
        tr.append(tdName, tdMinus, tdBar, tdPlus, tdValue);
        tbody.appendChild(tr);
        jogRows.push({ value: tdValue, marker });
    });
}

function holdButton(button, repeat, release) {
    let timer = null;
    const stop = () => {
        if (timer === null) return;
        clearInterval(timer);
        timer = null;
        button.classList.remove("held");
        release();
    };
    button.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        button.setPointerCapture?.(e.pointerId);
        button.classList.add("held");
        repeat();
        timer = setInterval(repeat, 150);
    });
    button.addEventListener("pointerup", stop);
    button.addEventListener("pointercancel", stop);
    button.addEventListener("lostpointercapture", stop);
    button.addEventListener("keydown", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); repeat(); } });
}

function setupButtons() {
    $("gripper-toggle").addEventListener("click", () => send("gripper", { close: !(lastState?.gripper.closed) }));
    $("halt").addEventListener("click", () => send("halt"));
    $("enable").addEventListener("click", () => send(lastState?.enabled === false ? "enable" : "disable"));
    $("reset-scene").addEventListener("click", () => send("reset_scene"));
    $("show-frustum").addEventListener("change", (e) => { if (frustum) frustum.visible = e.target.checked; });
}

// ---------------------------------------------------------------------------------------------------------------

async function main() {
    buildJogTable();
    setupButtons();
    updateJogTable(HOME_Q);
    cell = await (await fetch("cell.json")).json();
    viewer = new TesseractViewer($("view"));
    viewer.lookAt([1.7, -1.2, 1.0], [0.35, 0.0, 0.15]);
    await viewer.loadScene("ur5e_scene.glb");
    gripperLink = viewer.findLink("gripper_tcp");
    addPlaceTarget();
    setupCameras();
    viewer.setJointPositions(JOINTS, HOME_Q);
    viewer.beforeRender.unshift(() => applyJoints(performance.now()));
    updateBlocks(cell.blocks.map((b) => ({
        ...b, quaternion: [Math.cos((b.yaw || 0) / 2), 0, 0, Math.sin((b.yaw || 0) / 2)],
    })));
    window.ur5ePanel = { viewer, blocks, get q() { return shownQ.slice(); }, get state() { return lastState; } };

    transport = await openTransport(CHANNEL);
    transport.onmessage = (msg) => {
        switch (msg.event) {
            case "sandbox_ready": {
                const st = $("sandbox-status");
                st.textContent = msg.data ? "Connected" : "Waiting for the robot simulation...";
                st.classList.toggle("ready", !!msg.data);
                break;
            }
            case "state": onState(msg.data); break;
            case "blocks": updateBlocks(msg.data); break;
            case "capture": onCapture(msg.data); break;
            case "notice": showNotice(msg.data); break;
        }
    };
    send("hello");
    // Lets the relay know a camera renderer is open
    setInterval(() => send("panel_alive"), 2000);
    document.body.dataset.ready = "true";
}

main().catch((e) => {
    console.error(e);
    $("sandbox-status").textContent = "Failed to load the 3D view: " + e;
});
