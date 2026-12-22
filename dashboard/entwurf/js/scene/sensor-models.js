const SENSOR_REACH = 3.6;
const SENSOR_HALF_ANGLE = Math.PI / 3;
const SENSOR_STEEPEST = Math.tan(Math.PI / 3);
const SENSOR_TILT = 0.35;
const FIELD_RAYS = 60;
const FIELD_HEIGHT = 0.035;
const SENSOR_COLOR = "#6bd39c";
const FIELD_COLOR = "#7dffc0";

const sensorModels = new Map();

function createSensorBody() {
  const body = new THREE.Group();
  body.rotation.order = "YXZ";
  const shell = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.14, 0.1), matte("#ffffff", 0.4));
  const eye = new THREE.Mesh(
    new THREE.SphereGeometry(0.03, 12, 10),
    new THREE.MeshBasicMaterial({ color: SENSOR_COLOR }),
  );
  eye.position.z = 0.05;
  body.add(shell, eye);
  return { body, eye };
}

function createWallPieceBehind() {
  const geometry = new THREE.BoxGeometry(0.3, 1, WALL_THICKNESS);
  geometry.translate(0, 0.5, 0);
  const piece = new THREE.Mesh(
    geometry,
    flat({ color: "#aab2d0", transparent: true, opacity: 0.3, depthWrite: false }),
  );
  piece.visible = false;
  return piece;
}

function createSensorField() {
  const glass = {
    color: FIELD_COLOR,
    vertexColors: true,
    transparent: true,
    depthWrite: false,
    toneMapped: false,
  };
  const field = new THREE.Mesh(
    new THREE.BufferGeometry(),
    new THREE.MeshBasicMaterial({ ...glass, side: THREE.DoubleSide }),
  );
  const fieldEdge = new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial(glass));
  field.visible = fieldEdge.visible = false;
  field.frustumCulled = fieldEdge.frustumCulled = false;
  return { field, fieldEdge };
}

function addSensorModel(room, sensor) {
  const model = {
    room,
    ...createSensorBody(),
    ...createSensorField(),
    wallPiece: createWallPieceBehind(),
  };
  roomModels.get(room).contents.add(model.body);
  overlay.add(model.wallPiece, model.field, model.fieldEdge);
  sensorModels.set(sensor, model);
  seatSensor(sensor);
}

function removeSensorModel(sensor) {
  const { room, body, field, fieldEdge, wallPiece } = sensorModels.get(sensor);
  roomModels.get(room)?.contents.remove(body);
  overlay.remove(field, fieldEdge, wallPiece);
  for (const part of [field, fieldEdge, wallPiece]) disposeAll(part);
  sensorModels.delete(sensor);
}

const facingAngle = (sensor) => Math.atan2(sensor.nx, sensor.nz);

function lensOf(sensor) {
  const forward = SENSOR_WALL_GAP * Math.cos(SENSOR_TILT);
  return [
    sensor.x + sensor.nx * forward,
    sensor.y - SENSOR_WALL_GAP * Math.sin(SENSOR_TILT),
    sensor.z + sensor.nz * forward,
  ];
}

function viewingAngles(room, sensor) {
  const [lensX, , lensZ] = lensOf(sensor);
  const angles = Array.from(
    { length: FIELD_RAYS + 1 },
    (_, index) => -SENSOR_HALF_ANGLE + (index / FIELD_RAYS) * 2 * SENSOR_HALF_ANGLE,
  );
  if (room.shape)
    for (const [x, z] of placedOutlineOf(room)) {
      const turn = Math.atan2(x - lensX, z - lensZ) - facingAngle(sensor);
      const toCorner = Math.atan2(Math.sin(turn), Math.cos(turn));
      for (const offset of [-0.03, -0.001, 0.001, 0.03])
        if (Math.abs(toCorner + offset) < SENSOR_HALF_ANGLE) angles.push(toCorner + offset);
    }
  return angles.sort((a, b) => a - b);
}

function seenFloorStrips(room, sensor) {
  const [lensX, lensY, lensZ] = lensOf(sensor);
  const nearest = lensY / SENSOR_STEEPEST;
  const farthest = Math.sqrt(SENSOR_REACH ** 2 - lensY ** 2);
  return viewingAngles(room, sensor).map((turn) => {
    const dx = Math.sin(facingAngle(sensor) + turn);
    const dz = Math.cos(facingAngle(sensor) + turn);
    const end = Math.min(farthest, distanceToWall(room, lensX, lensZ, dx, dz));
    if (end <= nearest) return null;
    const floorPoint = (distance) => [lensX + dx * distance, FIELD_HEIGHT, lensZ + dz * distance];
    return { near: floorPoint(nearest), far: floorPoint(end) };
  });
}

function createVertexCollector() {
  const positions = [];
  const colors = [];
  return {
    add(points, alphas) {
      points.forEach((point, index) => {
        positions.push(...point);
        colors.push(1, 1, 1, alphas[index]);
      });
    },
    applyTo(mesh) {
      mesh.geometry.dispose();
      mesh.geometry = new THREE.BufferGeometry();
      mesh.geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
      mesh.geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 4));
    },
  };
}

function drawSensorField(room, sensor) {
  const { field, fieldEdge } = sensorModels.get(sensor);
  const lens = lensOf(sensor);
  const strips = seenFloorStrips(room, sensor);
  const surface = createVertexCollector();
  const edges = createVertexCollector();
  const alphaAt = ([x, , z]) => 0.3 - 0.2 * Math.min(1, Math.hypot(x - lens[0], z - lens[2]) / SENSOR_REACH);

  strips.forEach((strip, index) => {
    if (!strip) return;
    const { near, far } = strip;
    const next = strips[index + 1];
    const isOuterRay = !next || !strips[index - 1];
    if (isOuterRay) {
      surface.add([lens, near, far], [0.34, 0.05, 0.05]);
      edges.add([lens, near, lens, far, near, far], [1, 0.45, 1, 0.45, 0.45, 0.45]);
    }
    if (!next) return;
    const floorPart = [near, far, next.near, far, next.far, next.near];
    surface.add(floorPart, floorPart.map(alphaAt));
    surface.add([lens, near, next.near, lens, far, next.far], [0.34, 0.03, 0.03, 0.34, 0.03, 0.03]);
    edges.add([near, next.near, far, next.far], [0.45, 0.45, 0.45, 0.45]);
  });
  surface.applyTo(field);
  edges.applyTo(fieldEdge);
}

function seatSensor(sensor) {
  const { room, body, wallPiece } = sensorModels.get(sensor);
  const behind = SENSOR_WALL_GAP + WALL_THICKNESS / 2;
  body.position.set(sensor.x, sensor.y, sensor.z);
  body.rotation.set(SENSOR_TILT, facingAngle(sensor), 0);
  wallPiece.position.set(sensor.x - sensor.nx * behind, 0, sensor.z - sensor.nz * behind);
  wallPiece.rotation.y = facingAngle(sensor);
  drawSensorField(room, sensor);
}

function updateWallPieceBehind(room, sensor) {
  const { wallPiece } = sensorModels.get(sensor);
  const { walls, sunken } = roomModels.get(room);
  const { index } = wallBehindSensor(room, sensor);
  const wallTop = walls.find((wall) => wall.userData.index === index)?.scale.y ?? 0;
  const pieceTop = Math.min(WALL_HEIGHT, sensor.y + 0.14);
  wallPiece.visible = sunken < 0.3 && pieceTop - wallTop > 0.02;
  if (!wallPiece.visible) return;
  wallPiece.position.y = wallTop;
  wallPiece.scale.y = pieceTop - wallTop;
}

function updateSensorFields() {
  for (const [sensor, { room, field, fieldEdge }] of sensorModels) {
    const { mark, isHovered } = sensorMarks.get(sensor);
    const isShown = isHome() || room === view.room;
    field.visible = fieldEdge.visible = isShown && (isHovered || mark.classList.contains("held"));
  }
  wakeScene();
}

function sensorSees(room, sensor, x, z) {
  const dx = x - sensor.x;
  const dz = z - sensor.z;
  const distance = Math.hypot(dx, dz);
  if (roomAt(x, z) !== room || distance > SENSOR_REACH) return false;
  if (distance < 0.05) return true;
  const isInFront = (dx * sensor.nx + dz * sensor.nz) / distance >= Math.cos(SENSOR_HALF_ANGLE);
  return (
    isInFront && distanceToWall(room, sensor.x, sensor.z, dx / distance, dz / distance) >= distance - 0.05
  );
}
