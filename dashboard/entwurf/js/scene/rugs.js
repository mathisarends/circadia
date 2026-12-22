const DOORMAT_COLOR = "#4b4f5e";

function createSlab(width, depth, height, color) {
  const slab = new THREE.Mesh(new THREE.BoxGeometry(width, 0.02, depth), matte(color, 0.97));
  slab.position.y = height;
  slab.receiveShadow = true;
  return slab;
}

function createRug({ border, field, stripe }, area) {
  const isWide = area.width >= area.depth;
  const width = area.width * (isWide ? 0.65 : 0.58);
  const depth = area.depth * (isWide ? 0.56 : 0.6);
  const length = isWide ? width : depth;
  const rug = new THREE.Group();
  rug.add(createSlab(width, depth, 0.005, border));
  rug.add(createSlab(width - 0.16, depth - 0.16, 0.01, field));
  for (let position = -length / 2 + 0.24; position < length / 2 - 0.16; position += 0.3) {
    const slab = isWide
      ? createSlab(0.07, depth - 0.16, 0.0125, stripe)
      : createSlab(width - 0.16, 0.07, 0.0125, stripe);
    slab.position[isWide ? "x" : "z"] = position;
    rug.add(slab);
  }
  return rug;
}

function createDoormat(door) {
  const [dx, dz] = wayInside(door);
  const mat = door.horizontal
    ? createSlab(0.74, 0.5, 0.0065, DOORMAT_COLOR)
    : createSlab(0.5, 0.74, 0.0065, DOORMAT_COLOR);
  mat.position.x = door.x + dx * 0.42;
  mat.position.z = door.z + dz * 0.42;
  return mat;
}

function layRug(room) {
  const model = roomModels.get(room);
  if (model.rug) {
    model.contents.remove(model.rug);
    disposeAll(model.rug);
  }
  const area = mainRectangleOf(room);
  const rug = createRug(designOf(room).rug, area);
  rug.position.set(area.x + area.width / 2, 0, area.z + area.depth / 2);
  model.rug = new THREE.Group();
  model.rug.add(rug);

  const door = entrance();
  if (door && room === hall()) {
    const [dx, dz] = wayInside(door);
    const isInMainArea = contains({ ...area, shape: null }, door.x, door.z);
    if (isInMainArea) {
      rug.position.x += dx * 0.25;
      rug.position.z += dz * 0.25;
    }
    model.rug.add(createDoormat(door));
  }
  model.contents.add(model.rug);
}
