import * as T from "three";
import { OrbitControls } from "./controls/OrbitControls.js";
import { GLTFLoader } from "./loaders/GLTFLoader.js";
import { createYard } from "./yard.js";

const LAMPS = { run: [0x18c64f, 2], setup: [0xffa116, 1], down: [0xff2a1a, 0] };  // color, place from the top

/** The hall of tests/hall.oip. `choose` is called with the name of a machine somebody clicks. */
export async function createHall(canvas, labels, choose) {
  const renderer = new T.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  renderer.shadowMap.enabled = true;
  const scene = new T.Scene();
  scene.background = new T.Color(0xcfd9de);
  scene.add(new T.HemisphereLight(0xffffff, 0xb9c4cc, 2));
  const sun = new T.DirectionalLight(0xfffaf0, 2);
  sun.position.set(12, 30, 18);
  sun.castShadow = true;
  Object.assign(sun.shadow.camera, { left: -32, right: 32, top: 28, bottom: -28, near: 1, far: 80 });
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.normalBias = .04;
  scene.add(sun);
  const floor = new T.Mesh(new T.PlaneGeometry(58, 42), new T.MeshStandardMaterial({ color: 0xaab6bc, roughness: .9 }));
  floor.rotation.x = -Math.PI/2;
  floor.position.y = -.01;
  floor.receiveShadow = true;
  scene.add(floor);
  const camera = new T.PerspectiveCamera(34, 1, .5, 200);
  const control = new OrbitControls(camera, canvas);
  Object.assign(control, { maxPolarAngle: Math.PI*.47, minDistance: 6, maxDistance: 130, enableDamping: false });

  const layout = await fetch("/scene.json").then(r => r.json());
  const parts = layout.parts.filter(p => p.packageId);
  const slugs = [...new Set(parts.map(p => p.packageId.split(".")[1]))].filter(slug => slug !== "light");
  const loader = new GLTFLoader();
  const models = Object.fromEntries(await Promise.all(slugs.map(async slug => [slug, (await loader.loadAsync(`/models/${slug}.glb`)).scene])));
  for (const model of Object.values(models)) model.traverse(o => { if (o.isMesh) o.castShadow = o.receiveShadow = true; });

  const machines = new Map(), pallets = new Map();
  const dark = new T.MeshStandardMaterial({ color: 0x3c474e }), lamp = new T.CylinderGeometry(.2, .2, .34, 20);
  let last, group;
  for (const part of parts) {
    const slug = part.packageId.split(".")[1];
    const base = new T.Group();
    base.position.fromArray(part.position);
    base.rotation.y = part.rotationY;
    scene.add(base);
    if (slug === "light") {
      const lamps = [0, 1, 2].map(n => {
        const mesh = new T.Mesh(lamp, dark);
        mesh.position.y = .48+(2-n)*.37;
        base.add(mesh);
        return mesh;
      });
      const name = part.name.replace(/ light$/, "");
      machines.get(name).lamps = lamps;
      continue;
    }
    base.add(models[slug].clone());
    if (slug.startsWith("machine")) {
      last = { base, name: part.name, group, front: base.position.clone().add(new T.Vector3(0, 2, 1.3)) };
      base.userData.machine = part.name;
      machines.set(part.name, last);
    } else if (slug.startsWith("sign")) {
      group = part.name;
    } else if (slug === "operator") {
      last.operator = base;
    } else if (slug === "pallet") {
      if (!pallets.has(group)) pallets.set(group, []);
      pallets.get(group).push(base);
    }
  }
  let yard;
  const lit = Object.fromEntries(Object.entries(LAMPS).map(([key, [color]]) => [key, new T.MeshBasicMaterial({ color })]));
  const mark = new T.Mesh(new T.RingGeometry(1.9, 2.1, 48), new T.MeshBasicMaterial({ color: 0x0b62c4 }));
  mark.rotation.x = -Math.PI/2;
  mark.visible = false;
  scene.add(mark);

  const tags = new Map();
  for (const name of machines.keys()) {
    const tag = document.createElement("span");
    labels.append(tag);
    tags.set(name, tag);
  }
  const point = new T.Vector3();
  let chosen, asked;
  function draw() {
    asked ??= requestAnimationFrame(() => {
      asked = null;
      renderer.render(scene, camera);
      const { clientWidth: w, clientHeight: h } = canvas, taken = [];
      const order = [...machines.values()].sort((a, b) => (b.name === chosen)-(a.name === chosen) || (b.status === "down")-(a.status === "down")
        || camera.position.distanceTo(a.front)-camera.position.distanceTo(b.front));
      for (const machine of order) {
        const tag = tags.get(machine.name);
        const text = machine.name === chosen || camera.position.distanceTo(machine.front) < 24 ? machine.long : machine.short;
        if (tag.textContent !== text) tag.textContent = text;
        point.copy(machine.front).project(camera);
        const width = tag.textContent.length*6.6+18, x = (point.x+1)*w/2-width/2, y = (1-point.y)*h/2;
        const free = tag.textContent && point.z < 1 && x > 0 && y > 0 && x+width < w && y < h-20
          && !taken.some(([a, b, c]) => x < a+c && a < x+width && Math.abs(b-y) < 22);
        tag.hidden = !free;
        if (free) {
          taken.push([x, y, width]);
          tag.style.transform = `translate(${x}px,${y}px)`;
        }
      }
    });
  }
  function home() {
    control.target.set(yard ? -6.5 : 0, 0, yard ? 2 : .5);
    camera.position.set(0, 27, 34).multiplyScalar(Math.max(1, 1.6/camera.aspect)*(yard ? 1.36 : 1.04)).add(new T.Vector3(yard ? -6.5 : 0, 0, 0));
    control.update();
    draw();
  }
  function goods() {
    control.target.set(-27, 0, 14.5);
    camera.position.set(0, 12, 20).multiplyScalar(Math.max(1, 1.2/camera.aspect)).setX(-27).add(new T.Vector3(0, 0, 14.5));
    control.update();
    draw();
  }
  control.addEventListener("change", draw);
  new ResizeObserver(() => {
    const { clientWidth: w, clientHeight: h } = canvas;
    if (!w || !h) return;
    const first = !camera.userData.ready;
    camera.aspect = w/h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
    if (first) { camera.userData.ready = true; home(); }
    draw();
  }).observe(canvas);

  const ray = new T.Raycaster();
  function under(event) {
    const box = canvas.getBoundingClientRect();
    ray.setFromCamera(new T.Vector2((event.clientX-box.left)/box.width*2-1, 1-(event.clientY-box.top)/box.height*2), camera);
    let [hit] = ray.intersectObjects([...machines.values()].map(m => m.base));
    let node = hit?.object;
    while (node && !node.userData.machine) node = node.parent;
    return node?.userData.machine;
  }
  let down;
  canvas.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener("pointerup", e => {
    if (down && Math.hypot(e.clientX-down[0], e.clientY-down[1]) < 5) {
      const name = under(e);
      if (name) choose(name);
    }
  });
  canvas.addEventListener("pointermove", e => { if (!e.buttons) canvas.style.cursor = under(e) ? "pointer" : "grab"; });

  return {
    home,
    goods,
    select(name) {
      chosen = name;
      for (const [key, tag] of tags) tag.classList.toggle("chosen", key === name);
      mark.visible = !!name;
      if (name) mark.position.copy(machines.get(name).base.position).setY(.02);
      draw();
    },
    update(state) {
      for (const one of state.machines) {
        const machine = machines.get(one.name), at = LAMPS[one.status]?.[1];
        machine.status = one.status;
        machine.lamps.forEach((mesh, n) => { mesh.material = n === at ? lit[one.status] : dark; });
        if (machine.operator) machine.operator.visible = one.status === "run" || one.status === "setup";
        const tag = tags.get(one.name);
        tag.className = one.status+(one.name === chosen ? " chosen" : "");
        const own = one.status !== "closed" && one.work;
        machine.short = one.status === "down" ? one.reason : own ? `${own.good}/${own.target}` : "";
        machine.long = [one.status === "down" && `Störung: ${one.reason}`, one.status !== "down" && own && `${own.article} ${own.good}/${own.target}`, one.status !== "down" && !own && one.name]
          .find(Boolean);
      }
      if (state.yard && !yard) {
        yard = createYard(scene, models);
        home();
      }
      yard?.update(state.yard);
      for (const [name, stack] of pallets) stack.forEach((pallet, n) => { pallet.visible = n < state.queues[name].count; });
      draw();
    }
  };
}
