// Robot scene viewer for the UR5e panel, derived from the tesseract three.js viewer
// (https://github.com/johnwason/tesseract_visualization_threejs, resources/static/app.js, Apache-2.0,
// Copyright 2022 Wason Technology, LLC). Changes: an ES module class that draws into a given element, loads one
// glTF/GLB scene once (no polling, websocket, trajectories, markers or WebXR), and sets joint angles directly on the
// joint nodes instead of creating an animation clip for every update.
//
// The scene layout comes from tesseract_robotics_viewer's tesseract_env_to_gltf: link nodes, "jointparent" nodes
// with the fixed joint origin, and joint nodes with extras.tesseract_joint = {name, axis, type} (1, 2 revolute or
// continuous, 3 prismatic). The scene is Z up; it is placed under a node rotated -90 degrees about X.

import * as THREE from "./vendor/three/build/three.module.js";
import { OrbitControls } from "./vendor/three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "./vendor/three/examples/jsm/loaders/GLTFLoader.js";

export { THREE };

export class TesseractViewer {
    constructor(container) {
        this.container = container;
        this.scene = new THREE.Scene();
        this.scene.background = new THREE.Color("#e9edf2");

        const w = Math.max(container.clientWidth, 1), h = Math.max(container.clientHeight, 1);
        this.camera = new THREE.PerspectiveCamera(45, w / h, 0.02, 100);

        const renderer = new THREE.WebGLRenderer({ antialias: true });
        renderer.setPixelRatio(window.devicePixelRatio);
        renderer.setSize(w, h);
        renderer.outputColorSpace = THREE.SRGBColorSpace;
        container.appendChild(renderer.domElement);
        this.renderer = renderer;

        this.scene.add(new THREE.HemisphereLight(0xffffff, 0x404040, 0.9));
        const sun = new THREE.DirectionalLight(0xffffff, 0.5);
        sun.position.set(2, 4, 1);
        this.scene.add(sun);

        this.grid = new THREE.GridHelper(4, 16, 0x9aa4b2, 0xc8ced6);
        this.grid.position.y = -0.74;  // floor under the table legs
        this.scene.add(this.grid);

        // Z up world
        this.rootZUp = new THREE.Object3D();
        this.rootZUp.rotateX(-Math.PI / 2);
        this.scene.add(this.rootZUp);
        this.rootEnv = new THREE.Object3D();
        this.rootZUp.add(this.rootEnv);

        this.controls = new OrbitControls(this.camera, renderer.domElement);
        this.joints = {};
        this.beforeRender = [];

        new ResizeObserver(() => this.resize()).observe(container);
        renderer.setAnimationLoop(() => this.render());
    }

    /** Position the view camera; position and target are in the Z-up world frame */
    lookAt(position, target) {
        const toY = (p) => new THREE.Vector3(p[0], p[2], -p[1]);
        this.camera.position.copy(toY(position));
        this.controls.target.copy(toY(target));
        this.controls.update();
    }

    resize() {
        const w = Math.max(this.container.clientWidth, 1), h = Math.max(this.container.clientHeight, 1);
        this.camera.aspect = w / h;
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(w, h);
    }

    render() {
        for (const f of this.beforeRender) f();
        this.renderer.render(this.scene, this.camera);
    }

    async loadScene(url) {
        const gltf = await new Promise((resolve, reject) => new GLTFLoader().load(url, resolve, null, reject));
        gltf.scene.traverse((node) => {
            // The converter leaves out normals, so faces are lit the same from both sides
            if (node.material) {
                node.material.side = THREE.DoubleSide;
                // Matte surfaces: no glare in the simulated camera images
                if (node.material.roughness !== undefined) node.material.roughness = Math.max(node.material.roughness, 0.8);
                if (node.material.metalness !== undefined) node.material.metalness = Math.min(node.material.metalness, 0.2);
            }
        });
        this.rootEnv.add(gltf.scene);
        this.joints = this.findJoints();
        return gltf;
    }

    findJoints(names) {
        const ret = {};
        this.rootEnv.traverse((tf) => {
            const j = tf.userData && tf.userData.tesseract_joint;
            if (!j || (names && names.indexOf(j.name) === -1)) return;
            ret[j.name] = { name: j.name, node: tf, axis: new THREE.Vector3().fromArray(j.axis), type: j.type };
        });
        return ret;
    }

    findLink(name) {
        let ret = null;
        this.rootEnv.traverse((tf) => {
            if (tf.userData && tf.userData.tesseract_link && tf.userData.tesseract_link.name === name) ret = tf;
        });
        return ret;
    }

    setJointPositions(names, positions) {
        names.forEach((name, i) => {
            const j = this.joints[name];
            if (!j) return;
            if (j.type === 3) j.node.position.copy(j.axis).multiplyScalar(positions[i]);
            else j.node.quaternion.setFromAxisAngle(j.axis, positions[i]);
        });
    }
}
