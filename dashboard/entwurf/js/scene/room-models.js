const roomModels = new Map();

function createFloorMesh(material, height, model) {
  const mesh = new THREE.Mesh(new THREE.BufferGeometry(), material);
  mesh.position.y = height;
  mesh.frustumCulled = false;
  model.scene.add(mesh);
  return mesh;
}

function createRoomModel(room) {
  const design = designOf(room);
  const floorTexture = design.floor.clone();
  const gridTexture = dotTexture.clone();
  gridTexture.repeat.set(8, 8);
  floorTexture.needsUpdate = gridTexture.needsUpdate = true;

  const model = {
    scene: new THREE.Scene(),
    contents: new THREE.Group(),
    daylight: new THREE.HemisphereLight("#dfe8ff", "#8a7a68", 0),
    wallMaterial: matte(design.wall, 0.95),
    floorTexture,
    gridTexture,
    walls: [],
    rug: null,
    signature: "",
    glow: { brightness: 0, warmth: 70 },
    sunken: 1,
    risesAt: performance.now(),
    label: createRoomLabel(room),
  };
  model.scene.add(model.contents, model.daylight);
  model.floor = createFloorMesh(
    new THREE.MeshStandardMaterial({ roughness: 0.75, map: floorTexture }),
    0,
    model,
  );
  model.floor.receiveShadow = true;
  model.floor.userData.room = room;
  model.grid = createFloorMesh(
    flat({ map: gridTexture, transparent: true, opacity: 0, depthWrite: false }),
    0.03,
    model,
  );
  model.grid.visible = false;
  roomModels.set(room, model);
}

function removeRoomModel(room) {
  const model = roomModels.get(room);
  model.scene.traverse((part) => part.geometry?.dispose());
  model.floorTexture.dispose();
  model.gridTexture.dispose();
  model.daylight.dispose();
  model.label.remove();
  roomModels.delete(room);
}

function floorGeometry(room) {
  const outline = outlineOf(room);
  const xs = sortedStops(outline.map(([x]) => x));
  const zs = sortedStops(outline.map(([, z]) => z));
  const { rows } = cellsBetween(xs, zs, (x, z) => isInOutline(outline, x, z));
  const positions = [];
  const normals = [];
  const textureSpots = [];
  const addCorner = (x, z) => {
    positions.push(room.x + x, 0, room.z + z);
    normals.push(0, 1, 0);
    textureSpots.push(x / 2, (room.depth - z) / 2);
  };
  rows.forEach((row, rowIndex) =>
    row.forEach((filled, column) => {
      if (!filled) return;
      const [left, right] = [xs[column], xs[column + 1]];
      const [back, front] = [zs[rowIndex], zs[rowIndex + 1]];
      addCorner(left, back);
      addCorner(left, front);
      addCorner(right, back);
      addCorner(right, back);
      addCorner(left, front);
      addCorner(right, front);
    }),
  );
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(textureSpots, 2));
  return geometry;
}

const BOX_FACES = [
  { nx: 1, nz: 0 },
  { nx: -1, nz: 0 },
  { isTop: true },
  { isBottom: true },
  { nx: 0, nz: 1 },
  { nx: 0, nz: -1 },
];

function wallMaterials(model, wall) {
  return BOX_FACES.map((face) => {
    if (face.isTop) return cutWallTop;
    if (face.isBottom) return cutWallSide;
    const looksInside = face.nx === wall.nx && face.nz === wall.nz;
    const looksAlong = wall.horizontal ? face.nz === 0 : face.nx === 0;
    return looksInside || looksAlong ? model.wallMaterial : cutWallSide;
  });
}

function addWallPiece(model, wall, from, to, height) {
  const length = to - from;
  if (length < 0.02) return;
  const [width, depth] = wall.horizontal ? [length, WALL_THICKNESS] : [WALL_THICKNESS, length];
  const geometry = new THREE.BoxGeometry(width, 1, depth);
  geometry.translate(0, 0.5, 0);
  const mesh = new THREE.Mesh(geometry, wallMaterials(model, wall));
  const [x, z] = pointOnWall(wall, (from + to) / 2);
  mesh.position.set(x + (wall.nx * WALL_THICKNESS) / 2, 0, z + (wall.nz * WALL_THICKNESS) / 2);
  mesh.scale.y = height;
  mesh.receiveShadow = true;
  mesh.userData = { outwardX: -wall.nx, outwardZ: -wall.nz, index: wall.index, isShared: wall.isShared };
  model.scene.add(mesh);
  model.walls.push(mesh);
}

function buildWall(model, room, wall, height) {
  const outline = placedOutlineOf(room);
  const corner = outline[wall.index];
  const fillsInnerCorner = turnsInward(
    outline.at(wall.index - 1),
    corner,
    outline[(wall.index + 1) % outline.length],
  );
  const overlap = fillsInnerCorner ? WALL_THICKNESS : 0;
  const startsAtCorner = Math.abs(corner[wall.horizontal ? 0 : 1] - wall.from) < TINY;
  const openings = doorsInWall(wall)
    .map(({ along, width }) => ({
      from: wall.from + along - width / 2,
      to: wall.from + along + width / 2,
    }))
    .sort((a, b) => a.from - b.from);

  let start = wall.from - (startsAtCorner ? overlap : 0);
  for (const opening of openings) {
    addWallPiece(model, wall, start, opening.from, height);
    start = opening.to;
  }
  addWallPiece(model, wall, start, wall.to + (startsAtCorner ? 0 : overlap), height);
}

function rebuildWalls(model, room, walls) {
  const heights = new Map(
    model.walls.map((mesh) => [`${mesh.userData.outwardX},${mesh.userData.outwardZ}`, mesh.scale.y]),
  );
  for (const mesh of model.walls) {
    model.scene.remove(mesh);
    mesh.geometry.dispose();
  }
  model.walls = [];
  for (const wall of walls) buildWall(model, room, wall, heights.get(`${-wall.nx},${-wall.nz}`) ?? 0.03);
}

function shapeRoomModel(room) {
  const model = roomModels.get(room);
  const walls = wallsOf(room).map((wall) => ({ ...wall, isShared: hasNeighbourBehind(room, wall) }));
  const signature = JSON.stringify([
    pick(room, FLOOR_KEYS),
    doorsOf(room),
    walls.map((wall) => wall.isShared),
    room === hall(),
  ]);
  if (model.signature === signature) return;
  model.signature = signature;

  model.floor.geometry.dispose();
  model.floor.geometry = model.grid.geometry = floorGeometry(room);
  rebuildWalls(model, room, walls);
  layRug(room);
  refreshShadows(room);
}

function shapeAllRooms() {
  for (const room of rooms) shapeRoomModel(room);
}
