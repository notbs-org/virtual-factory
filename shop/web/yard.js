import * as T from "three";

/** Goods in, at the left front of the hall: gate, truck, pallets, shelves and two people. Simple shapes made here. */
export function createYard(scene, models) {
  const material = Object.fromEntries(Object.entries({ white: 0xe4e9ec, blue: 0x0b4f86, dark: 0x22292e, steel: 0x8d989e, orange: 0xd9731a, ground: 0x8f9aa0, yellow: 0xe2ae1c, box: 0xb98a55 })
    .map(([name, color]) => [name, new T.MeshStandardMaterial({ color, roughness: .7 })]));
  const all = new T.Group();
  scene.add(all);
  function box(parent, color, x, y, z, w, h, d) {
    const mesh = new T.Mesh(new T.BoxGeometry(w, h, d), material[color]);
    mesh.position.set(x, y+h/2, z);
    mesh.castShadow = mesh.receiveShadow = true;
    parent.add(mesh);
    return mesh;
  }
  function put(model, x, z, turn = 0) {
    const own = models[model].clone();
    own.position.set(x, 0, z);
    own.rotation.y = turn;
    all.add(own);
    return own;
  }
  box(all, "ground", -36, -.06, 14, 14, .05, 14);
  for (const z of [11.6, 15.4]) box(all, "yellow", -28.9, 0, z, .3, 4.2, .3);  // the gate
  box(all, "yellow", -28.9, 4.2, 13.5, .3, .35, 4.1);
  box(all, "dark", -28.4, 0, 13.5, 1, .04, 3.4);

  const truck = new T.Group();  // its back to the gate
  box(truck, "dark", -4.2, .55, 0, 8.6, .25, 2.2);
  box(truck, "white", -3.3, .8, 0, 6.4, 2.6, 2.5);
  box(truck, "blue", -7.6, .6, 0, 1.9, 2.3, 2.4);
  box(truck, "dark", -8.58, 1.7, 0, .06, .8, 2);
  for (const x of [-7.5, -2.4, -1.2]) for (const z of [-1.05, 1.05]) {
    const wheel = new T.Mesh(new T.CylinderGeometry(.5, .5, .32, 20), material.dark);
    wheel.rotation.x = Math.PI/2;
    wheel.position.set(x, .5, z);
    wheel.castShadow = true;
    truck.add(wheel);
  }
  all.add(truck);
  const second = truck.clone();  // others wait behind it
  all.add(second);

  const floor = Array.from({ length: 15 }, (_, n) => put("pallet", -26.6+(n%3)*1.45, 10.9+Math.floor(n/3)*1.1));
  const shelves = Array.from({ length: 13 }, (_, n) => {  // in two rows, each shelf with six places
    const own = new T.Group();
    own.position.set(-20.9+(n%7)*1.15, 0, n < 7 ? 19.4 : 16.9);
    for (const x of [-.55, .55]) for (const z of [-.4, .4]) box(own, "blue", x, 0, z, .06, 2.9, .06);
    for (const y of [.12, 1.05, 1.98]) box(own, "orange", 0, y, 0, 1.1, .07, .85);
    const boxes = [.19, 1.12, 2.05].flatMap(y => [-.26, .26].map(x => box(own, "box", x, y, 0, .46, .55, .65)));
    all.add(own);
    return boxes;
  });
  const people = [0, 1].map(() => put("operator", 0, 0));
  const places = { unload: [-27.9, 12.6, -Math.PI/2], check: [-22, 12.6, -Math.PI/2], store: [-19.5, 15.4, 0] };

  return {
    /** What NABS has in stock fills the shelves, measured by the most that was seen of each part. */
    update(yard) {
      all.visible = !!yard;
      if (!yard) return;
      const outside = yard.trucks.filter(one => one.status === "waiting");
      truck.visible = outside.length > 0;
      truck.position.set(-29.2, 0, 13.5);
      second.visible = outside.length > 1;
      second.position.set(-32, 0, 18.2);
      const loose = yard.trucks.reduce((sum, one) => sum+(one.status === "unloaded" ? one.pallets : one.here ?? 0), 0);
      floor.forEach((pallet, n) => { pallet.visible = n < loose; });
      shelves.forEach((boxes, n) => {
        const own = yard.shelves[n], full = own ? Math.ceil(6*Math.max(0, own.stock-own.gate)/Math.max(1, own.usual)) : 0;
        boxes.forEach((one, place) => { one.visible = place < full; });
      });
      people.forEach((person, n) => {
        const { task } = yard.people[n], [x, z, turn] = places[task] ?? [-23.5+n*1.2, 10.2, 0];
        person.visible = yard.open;
        person.position.set(x, 0, z+(task ? n*.9 : 0));
        person.rotation.y = turn;
      });
    }
  };
}
