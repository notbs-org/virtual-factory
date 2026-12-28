import * as T from "three";
import { OrbitControls } from "./controls/OrbitControls.js";
import { GLTFLoader } from "./loaders/GLTFLoader.js";

const cube = new T.BoxGeometry();
const materials = new Map();
function box(parent, color, size, pos) {
  if (!materials.has(color)) materials.set(color, new T.MeshStandardMaterial({ color }));
  const mesh = new T.Mesh(cube, materials.get(color));
  mesh.scale.fromArray(size);
  mesh.position.fromArray(pos);
  mesh.castShadow = mesh.receiveShadow = true;
  parent.add(mesh);
  return mesh;
}

function conveyor(base, part) {
  const { width, length, segments } = part.params;
  const rollers = part.id === "outfeed";
  const len = rollers ? length : segments[0][0];
  if (!rollers) base.translateX(len/2);
  box(base, 0x243b45, [len, .15, width], [0, -.09, 0]);
  for (const sign of [-1, 1]) {
    box(base, 0x758993, [len, .18, .045], [0, -.08, sign*width/2]);
    box(base, 0x117d80, [len, .06, .048], [0, -.09, sign*width/2]);
    for (const x of [-len*.4, 0, len*.4]) {
      box(base, 0x5d7380, [.082, .72, .082], [x, -.43, sign*.34]);
      box(base, 0x20323d, [.18, .055, .18], [x, -.774, sign*.34]);
    }
  }
  const count = Math.floor(len/(rollers ? .12 : .38));
  const strips = Array.from({length: count}, () => box(base, rollers ? 0xabbcc4 : 0x546a6e,
    [rollers ? .09 : .025, .02, width-.05], [0, -.01, 0]));
  return travel => strips.forEach((s, i) => {
    s.position.x = ((i*len/count+travel)%len)-len/2;
  });
}

function robot(base, part, rig, model, material) {
  // The MIT-licensed OIP rig defines the hierarchy, mesh offsets and joint axes.
  const links = {};
  for (const spec of rig.geometry.links) {
    const node = new T.Group();
    links[spec.name] = node;
    (spec.parent ? links[spec.parent] : base).add(node);
    node.position.fromArray(spec.offset);
    if (spec.quat) node.quaternion.fromArray(spec.quat);
    if (spec.shape.node) {
      const mesh = new T.Mesh(model.getObjectByName(spec.shape.node).geometry, material);
      mesh.castShadow = mesh.receiveShadow = true;
      node.add(mesh);
    }
  }
  const joints = rig.geometry.joints.filter(j => j.type === "revolute")
    .map(j => ({ node: links[j.link], axis: new T.Vector3(...j.axis), key: j.name }));
  const home = Object.fromEntries(joints.map((j, i) => [j.key, part.params.waypoints[0][i]*Math.PI/180]));
  const hydraulics = rig.geometry.links.filter(s => s.aim);
  const target = new T.Vector3();
  function move(values = home) {
    for (const j of joints) j.node.quaternion.setFromAxisAngle(j.axis, values[j.key]);
    for (const spec of hydraulics) {
      links[spec.name].lookAt(links[spec.aim.target].getWorldPosition(target));
    }
  }
  move();
  return move;
}

function floor(scene) {
  box(scene, 0xa2b0b9, [80, .1, 80], [0, -.055, 0]);
  const grid = new T.GridHelper(80, 80, 0x8699a4, 0x8699a4);
  grid.material.transparent = true;
  grid.material.opacity = .4;
  scene.add(grid);
  for (const z of [-2.75, 2.45]) box(scene, 0xffc749, [11.4, .005, .075], [0, .003, z]);
  for (const sign of [-1, 1]) {
    box(scene, 0xffc749, [.075, .005, 5.2], [sign*5.7, .003, -.15]);
    for (let i=0; i<10; i++) {
      box(scene, 0x31434c, [.12, .005, .3], [sign*5.53, .004, -2.35+i*.5]).rotation.y = -.55;
    }
  }
}

function fence(base, length) {
  const bars = new T.InstancedMesh(cube, new T.MeshStandardMaterial({ color: 0x344c56 }), 151);
  const matrix = new T.Matrix4();
  for (let i=0; i<=120; i++) {
    matrix.makeScale(i%20 ? .009 : .06, 2.3, .04).setPosition(length*i/120, 1.15, 0);
    bars.setMatrixAt(i, matrix);
  }
  for (let i=0; i<30; i++) {
    matrix.makeScale(length, i%29 ? .009 : .05, .035).setPosition(length/2, .08+i*.076, 0);
    bars.setMatrixAt(121+i, matrix);
  }
  base.add(bars);
}

export async function createCell(canvas) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  const scene = new T.Scene();
  scene.background = new T.Color(0xd3dde2);
  scene.fog = new T.Fog(0xd3dde2, 14, 33);
  scene.add(new T.HemisphereLight(0xfffaff, 0xbdcadd, 1.85));
  const sun = new T.DirectionalLight(0xfffaf0, 2.25);
  sun.position.set(4, 10, 4);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: .1, far: 26 });
  sun.shadow.mapSize.set(1024, 1024);
  sun.shadow.normalBias = .012;
  scene.add(sun);
  const camera = new T.PerspectiveCamera(36, 1, .05, 96);
  const control = new OrbitControls(camera, canvas);
  control.enablePan = false;
  control.maxPolarAngle = Math.PI*.48;
  control.minDistance = 3;
  control.maxDistance = 32;
  function draw() { renderer.render(scene, camera); }
  function home() {
    control.target.set(.68, .68, 0);
    camera.position.set(5, 6.7, 10).normalize().multiplyScalar(Math.max(11, 20/camera.aspect));
    camera.position.add(control.target);
    control.update();
    draw();
  }
  control.addEventListener("change", draw);
  new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = canvas;
    if (!(w && h)) return;
    camera.aspect = w/h;
    camera.updateProjectionMatrix();
    renderer.setSize(w,h,false);
    home();
  }).observe(canvas);

  const [layout, rig, model, texture] = await Promise.all([
    fetch("/scene.json").then(r => r.json()), fetch("/rig.json").then(r => r.json()),
    new GLTFLoader().loadAsync("/robot.glb"), new T.TextureLoader().loadAsync("/color.webp")
  ]);
  texture.flipY = false;
  texture.colorSpace = T.SRGBColorSpace;
  const material = new T.MeshStandardMaterial({map: texture, roughness: .56, metalness: .15});
  const robots = {}, belts = {}, eyes = {}, lights = [], cargo = new Map();
  floor(scene);
  for (const part of layout.parts) {
    const base = new T.Group();
    scene.add(base);
    base.position.fromArray(part.position);
    base.rotation.y = part.rotationY;
    switch (part.packageId) {
      case "oip.belt-conveyor": case "oip.roller-conveyor":
        belts[part.id] = conveyor(base, part); break;
      case "oip.six-axis-robot":
        robots[part.id] = robot(base, part, rig, model.scene, material); break;
      case "oip.fence": fence(base, part.params.length); break;
      case "oip.diffuse-sensor":
        box(base, 0x132d3d, [.14,.27,.12], [0,.08,0]);
        eyes[part.id] = box(base, 0x56ffc3, [.11,.035,.1], [0,.23,0]);
        eyes[part.id].material = new T.MeshBasicMaterial({ color: 0x35f2b5 });
        break;
      case "oip.stack-light":
        box(base, 0x47535d, [.06,.9,.06], [0,-.35,0]);
        for (const height of [.34, .16]) {
          const lamp = box(base, 0x47535d, [.13,.16,.13], [0,height,0]);
          lamp.material = new T.MeshBasicMaterial();
          lights.push(lamp);
        }
    }
  }
  home();
  let animation, pending, lastDraw = 0, received;
  function update(frame) {
    // Drop intermediate network samples if the browser draws more slowly than the PLC.
    pending = frame;
    received = performance.now();
    if (!animation) animation = requestAnimationFrame(render);
  }
  function render(now) {
    animation = null;
    const frame = pending;
    const remaining = Math.max(0, received + 100 - now);
    const elapsed = Math.max(1, now - lastDraw);
    const fraction = elapsed / (remaining + elapsed);
    lastDraw = now;
    const moving = [];
    for (const [id, move] of Object.entries(robots)) {
      if (!frame) { move.last = null; move(); continue; }
      const from = move.last || frame.joints[id], to = frame.joints[id];
      moving.push(t => {
        move.last = Object.fromEntries(Object.keys(to).map(k => [k, from[k]+(to[k]-from[k])*t]));
        move(move.last);
      });
    }
    for (const [id, move] of Object.entries(belts)) move(frame?.belts[id] ?? 0);
    for (const [id, led] of Object.entries(eyes)) led.material.color.set(frame?.eyes[id] ? 0x2dffc1 : 0x486573);
    lights[0].material.color.set(frame?.runningLight ? 0x2dffc1 : 0x246e59);
    lights[1].material.color.set(frame?.waitingLight ? 0xffae38 : 0x82511c);
    const seen = new Set();
    for (const [id, ...v] of frame?.boxes ?? []) {
      seen.add(id);
      const pos = new T.Vector3().fromArray(v), rot = new T.Quaternion().fromArray(v, 3);
      if (!cargo.has(id)) {
        const color = new T.Color().fromArray(v, 10).convertSRGBToLinear().getHex();
        const mesh = box(scene, color, v.slice(7,10).map(n => 2*n), v);
        mesh.quaternion.copy(rot);
        cargo.set(id, mesh);
      }
      const mesh = cargo.get(id), start = mesh.position.clone(), q = mesh.quaternion.clone();
      moving.push(t => { mesh.position.lerpVectors(start, pos, t); mesh.quaternion.slerpQuaternions(q, rot, t); });
    }
    for (const [id, mesh] of cargo) {
      if (!seen.has(id)) { scene.remove(mesh); cargo.delete(id); }
    }
    for (const move of moving) move(fraction);
    draw();
    if (frame && remaining) animation = requestAnimationFrame(render);
  }
  return { home, update };
}
