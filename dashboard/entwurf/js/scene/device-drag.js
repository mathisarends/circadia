const LAMP_WALL_GAP = 0.22;
const LAMP_MIDDLE_SNAP = 0.07;

const plumbLine = createPlumbLine();

function createPlumbLine() {
  const line = new THREE.Mesh(
    new THREE.CylinderGeometry(0.006, 0.006, CEILING_LAMP_HEIGHT, 6),
    flat({ color: "#fff", transparent: true, opacity: 0.55 }),
  );
  line.position.y = CEILING_LAMP_HEIGHT / 2;
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(0.1, 0.125, 40),
    flat({ color: "#fff", transparent: true, opacity: 0.9, side: THREE.DoubleSide }),
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.04;
  const group = new THREE.Group();
  group.add(line, ring);
  group.visible = false;
  overlay.add(group);
  return group;
}

function showPlumbLine(device, isCarried) {
  plumbLine.visible = isCarried && device.kind === "ceiling";
  if (plumbLine.visible) plumbLine.position.set(device.x, 0, device.z);
  updateSensorFields();
}

function anchorOf(device) {
  const lampHeight = device.kind === "ceiling" ? CEILING_LAMP_HEIGHT : 0;
  return projectToStage(device.x, isLamp(device) ? lampHeight : device.y, device.z);
}

function offsetFromShade(lamp) {
  const [anchorX, anchorY] = anchorOf(lamp);
  const [shadeX, shadeY] = projectToStage(...lampShadePoint(lamp));
  return { x: anchorX - shadeX, y: anchorY - shadeY };
}

function moveDeviceToRoom(device, room) {
  const before = roomOf(device);
  if (before === room) return;
  removeFrom(deviceListIn(before, device), device);
  deviceListIn(room, device).push(device);
  if (isLamp(device)) return rebuildLampModel(room, device);
  removeSensorModel(device);
  addSensorModel(room, device);
  updateSensorFields();
}

const snapToMiddle = (value, middle) => (Math.abs(value - middle) < LAMP_MIDDLE_SNAP ? middle : value);

function carryLamp(lamp, point, reachableRooms) {
  const [x, z] = pointAtHeight(point, lamp.kind === "ceiling" ? CEILING_LAMP_HEIGHT : 0);
  const room = reachableRooms.find((candidate) => contains(candidate, x, z)) ?? roomOf(lamp);
  moveDeviceToRoom(lamp, room);
  [lamp.x, lamp.z] = keepInside(room, x, z, LAMP_WALL_GAP);
  if (lamp.kind === "ceiling") {
    const area = rectanglesOf(room).find((part) => contains({ ...part, shape: null }, lamp.x, lamp.z));
    lamp.x = snapToMiddle(lamp.x, area.x + area.width / 2);
    lamp.z = snapToMiddle(lamp.z, area.z + area.depth / 2);
  }
  seatLamp(lamp);
  plumbLine.position.set(lamp.x, 0, lamp.z);
}

function hitOnSide(side, { origin, direction }) {
  const approach = direction.x * side.nx + direction.z * side.nz;
  const distance = (SENSOR_WALL_GAP - side.gapTo(origin.x, origin.z)) / approach;
  return {
    distance,
    facesViewer: approach < -0.001,
    height: origin.y + direction.y * distance,
    along: side.alongOf(origin.x + direction.x * distance, origin.z + direction.z * distance),
  };
}

function sensorPlaceHit(sides, ray) {
  const hits = sides
    .map(({ room, side }) => ({ room, side, ...hitOnSide(side, ray) }))
    .filter(
      ({ side, distance, facesViewer, height, along }) =>
        facesViewer &&
        distance > 0 &&
        height > 0 &&
        height < WALL_HEIGHT + 0.1 &&
        along > 0 &&
        along < side.length,
    );
  if (!hits.length) return null;
  const { room, side, along, height, distance } = hits.reduce((a, b) => (b.distance < a.distance ? b : a));
  return { room, distance, place: sensorPlaceOn(side, along, height) };
}

function sensorPlaceNearest(sides, ray, point) {
  const places = sides
    .map(({ room, side }) => ({ room, side, ...hitOnSide(side, ray) }))
    .filter(({ distance }) => distance > 0 && distance < FAR_AWAY)
    .map(({ room, side, along, height }) => {
      const place = sensorPlaceOn(side, along, height);
      const [x, y] = projectToStage(place.x, place.y, place.z);
      return { room, place, offset: distanceBetween({ x, y }, point) };
    });
  return places.length ? places.reduce((a, b) => (b.offset < a.offset ? b : a)) : null;
}

function carrySensor(sensor, point, reachableRooms) {
  const { origin, direction } = rayThrough(point);
  const ray = { origin: origin.clone(), direction: direction.clone() };
  const sidesOf = (room) => wallSidesOf(room).map((side) => ({ room, side }));
  const sides = reachableRooms.flatMap(sidesOf);
  const floorDistance = -ray.origin.y / ray.direction.y;
  const [floorX, floorZ] = floorPointAt(point);
  const roomBelow = reachableRooms.find((room) => contains(room, floorX, floorZ));

  const hit = sensorPlaceHit(sides, ray);
  const floorIsCloser = roomBelow && floorDistance < (hit?.distance ?? Infinity);
  const found =
    hit && !floorIsCloser ? hit : sensorPlaceNearest(roomBelow ? sidesOf(roomBelow) : sides, ray, point);
  if (!found) return;
  moveDeviceToRoom(sensor, found.room);
  Object.assign(sensor, found.place);
  seatSensor(sensor);
}

function carryDevice(device, point) {
  const reachableRooms = isHome() ? rooms : [view.room];
  if (isLamp(device)) carryLamp(device, point, reachableRooms);
  else carrySensor(device, point, reachableRooms);
  wakeScene();
}

function nudgeDevice(device, key) {
  const dx = { ArrowLeft: -0.1, ArrowRight: 0.1 }[key] ?? 0;
  const dy = { ArrowUp: -0.1, ArrowDown: 0.1 }[key] ?? 0;
  const room = roomOf(device);
  if (isLamp(device)) {
    [device.x, device.z] = keepInside(room, device.x + dx, device.z + dy, LAMP_WALL_GAP);
    seatLamp(device);
  } else {
    const side = wallBehindSensor(room, device);
    Object.assign(device, sensorPlaceOn(side, side.alongOf(device.x, device.z) + dx, device.y - dy));
    seatSensor(device);
  }
  wakeScene();
}

function pickUpDevice(device, element, point, offset, { undo = undoForDevice(device), isNew = false } = {}) {
  stopFilm();
  drag = { kind: "device", device, element, offset, undo, isNew, isOut: false };
  view.hoveredLamp = null;
  for (const held of [element, markOf(device)]) held.classList.add("held");
  marks.classList.add("busy");
  openDropzone("Weglegen");
  showPlumbLine(device, true);
}

function dragDevice(point) {
  const { device, element, offset } = drag;
  updateDropzone(point);
  element.classList.toggle("gone", drag.isOut);
  if (!drag.isOut) carryDevice(device, { x: point.x + offset.x, y: point.y + offset.y });
}

function putDownDevice() {
  const { device, element, undo, isNew, isOut } = drag;
  drag = null;
  for (const held of [element, markOf(device)]) held.classList.remove("held", "gone");
  marks.classList.remove("busy");
  closeDropzone();
  showPlumbLine(device, false);
  if (isOut) stowDevice(device);
  else if (isNew) blinkDevice(device);
  if (!(isOut && isNew)) undoSteps.push(undo);
  finishArranging();
}

function makeDeviceMovable(element, device, onTap) {
  makeDraggable(element, {
    ignore: ".card button",
    onPress: () => (element.querySelector("button") ?? element).focus({ preventScroll: true }),
    onStart: (start) => {
      const [x, y] = anchorOf(device);
      pickUpDevice(device, element, start, { x: x - start.x, y: y - start.y });
    },
    onMove: dragDevice,
    onEnd: putDownDevice,
    onTap,
  });
  element.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onTap();
    } else if (event.key.startsWith("Arrow")) {
      event.preventDefault();
      if (isLamp(device) && !event.shiftKey) return stepLampLight(device, event.key);
      undoSteps.push(undoForDevice(device));
      nudgeDevice(device, event.key);
      finishArranging();
    }
  });
}

function stepLampLight(lamp, key) {
  const brightnessStep = { ArrowUp: 5, ArrowDown: -5 }[key] ?? 0;
  const warmthStep = { ArrowLeft: -5, ArrowRight: 5 }[key] ?? 0;
  stepLight(lamp, shownPhaseIndex(), brightnessStep, warmthStep);
}
