const PRESS_MOVES_AFTER = 6;
const MOUSE_REACH = 9;
const FINGER_REACH = 15;
const RESIZE_CURSORS = ["ew-resize", "nwse-resize", "ns-resize", "nesw-resize"];

let press = null;

function roomUnderPoint(point) {
  rayThrough(point);
  const floors = rooms.map((room) => roomModels.get(room).floor);
  return raycaster.intersectObjects(floors)[0]?.object.userData.room;
}

function cornerNear(point, candidates, reach) {
  const corners = candidates.flatMap((room) =>
    placedOutlineOf(room).map(([x, z], index) => {
      const [screenX, screenY] = projectToStage(x, 0, z);
      const distance = distanceBetween(point, { x: screenX, y: screenY });
      return { room, index, isCorner: true, x, z, distance };
    }),
  );
  return closestWithin(corners, reach * 1.7);
}

function wallNear(point, candidates, reach) {
  const walls = candidates.flatMap((room) =>
    wallsOf(room).map((wall) => {
      const [x0, z0, x1, z1] = wallEnds(wall);
      const [ax, ay] = projectToStage(x0, 0, z0);
      const [bx, by] = projectToStage(x1, 0, z1);
      const lengthSquared = (bx - ax) ** 2 + (by - ay) ** 2;
      const share = clamp(((point.x - ax) * (bx - ax) + (point.y - ay) * (by - ay)) / lengthSquared, 0, 1);
      const distance = Math.hypot(point.x - ax - share * (bx - ax), point.y - ay - share * (by - ay));
      return {
        room,
        index: wall.index,
        isCorner: false,
        x: x0 + share * (x1 - x0),
        z: z0 + share * (z1 - z0),
        distance,
      };
    }),
  );
  return closestWithin(walls, reach);
}

function closestWithin(grips, reach) {
  const near = grips.filter(({ distance }) => distance < reach);
  return near.length ? near.reduce((a, b) => (b.distance < a.distance ? b : a)) : null;
}

function gripNear(point, reach) {
  const roomBelow = roomUnderPoint(point);
  const candidates = roomBelow ? [roomBelow] : rooms;
  return cornerNear(point, candidates, reach) ?? wallNear(point, candidates, reach);
}

function resizeCursor({ room, index, isCorner, x, z }) {
  const walls = wallsOf(room);
  const inward = isCorner ? [walls[index], walls.at(index - 1)] : [walls[index]];
  const [ax, ay] = projectToStage(x, 0, z);
  const [bx, by] = projectToStage(
    x + sum(inward.map((wall) => wall.nx)) * 0.3,
    0,
    z + sum(inward.map((wall) => wall.nz)) * 0.3,
  );
  const eighth = Math.round(((Math.atan2(by - ay, bx - ax) + Math.PI) / Math.PI) * 4);
  return RESIZE_CURSORS[eighth % 4];
}

function changeFloor(room, was, floor) {
  Object.assign(room, floor);
  const isMovedOnly =
    floor.width === was.floor.width && floor.depth === was.floor.depth && same(floor.shape, was.floor.shape);
  const dx = isMovedOnly ? floor.x - was.floor.x : 0;
  const dz = isMovedOnly ? floor.z - was.floor.z : 0;
  letDoorsFollow(was.doors, room, dx, dz);
  for (const [lamp, before] of was.lamps) {
    [lamp.x, lamp.z] = isMovedOnly
      ? [before.x + dx, before.z + dz]
      : keepInside(room, before.x, before.z, LAMP_WALL_GAP);
    seatLamp(lamp);
  }
  for (const [sensor, before] of was.sensors) {
    Object.assign(sensor, before, { x: before.x + dx, z: before.z + dz });
    if (!isMovedOnly) keepSensorOnWall(room, sensor);
    seatSensor(sensor);
  }
  syncDoors();
  shapeAllRooms();
  for (const person of [resident, visitor]) keepPersonInRoom(person);
  wakeScene();
}

function takeRoom(room, point, { grip = null, undo = rememberHome(), isNew = false, withMouse = true } = {}) {
  stopFlight();
  stopFilm();
  chooseLamp(null);
  drag = {
    kind: "room",
    room,
    grip,
    reshape: grip && createReshaper(room, grip),
    undo,
    isNew,
    withMouse,
    isOut: false,
    from: floorPointAt(point),
    was: {
      floor: { ...pick(room, FLOOR_KEYS) },
      lamps: room.lamps.map((lamp) => [lamp, deviceData(lamp)]),
      sensors: room.sensors.map((sensor) => [sensor, deviceData(sensor)]),
      doors: rememberDoors(),
    },
  };
  marks.classList.add("busy");
  roomModels.get(room).label.classList.add("held");
  if (!grip) openDropzone("Löschen");
  wakeScene();
}

function pullGrip(dx, dz) {
  const { room, grip, reshape, was } = drag;
  const floor = reshape(grip.x + dx, grip.z + dz);
  if (floor && !same(floor, pick(room, FLOOR_KEYS))) changeFloor(room, was, floor);
  showRoomGrips(room);
}

function pushRoom(point, dx, dz) {
  const { room, was } = drag;
  if (rooms.length > 1) updateDropzone(point);
  roomModels.get(room).label.classList.toggle("gone", drag.isOut);
  if (drag.isOut) return hideFloorLines();
  const place = nearestFreePlace(room, was.floor.x + dx, was.floor.z + dz);
  const floor = { ...was.floor, ...place };
  if (!same(floor, pick(room, FLOOR_KEYS))) changeFloor(room, was, floor);
  showAlignment(room);
}

function dragRoom(point) {
  const [x, z] = floorPointAt(point);
  const [startX, startZ] = drag.from;
  if (drag.grip) pullGrip(x - startX, z - startZ);
  else pushRoom(point, x - startX, z - startZ);
}

function letRoomGo(cancelled) {
  const { room, undo, isNew, withMouse, isOut, was } = drag;
  drag = null;
  marks.classList.remove("busy");
  roomModels.get(room).label.classList.remove("held", "gone");
  closeDropzone();
  hideFloorLines();
  sceneCanvas.dataset.grip = "";
  if (cancelled || (isOut && isNew)) undo();
  else {
    if (isOut || isNew || !same(was.floor, pick(room, FLOOR_KEYS))) undoSteps.push(undo);
    noteLostDoors(was.doors);
    if (isOut) dropRoom(room);
    giveMissingDoors();
    keepSensorsOnWalls();
  }
  syncScene();
  fitHomeInView();
  finishArranging();
  if (isNew && !isOut && !cancelled && withMouse) nameRoomOnLabel(room);
}

function bringRoom(room, point, withMouse) {
  const undo = rememberHome();
  const [x, z] = floorPointAt(point);
  const wanted = { x: x - room.width / 2, z: z - room.depth / 2 };
  Object.assign(room, nearestFreePlace(room, wanted.x, wanted.z));
  rooms.push(room);
  syncScene();
  takeRoom(room, point, { undo, isNew: true, withMouse });
  Object.assign(drag.was.floor, wanted);
}

function startPress(event, element, room = null) {
  const point = pointInStage(event);
  const withMouse = event.pointerType === "mouse";
  const canGrab = isHome() && event.button === 0 && !drag;
  const grip = canGrab && !room ? gripNear(point, withMouse ? MOUSE_REACH : FINGER_REACH) : null;
  press = {
    element,
    point,
    grip,
    withMouse,
    turnBefore: cameraTurn,
    room: canGrab ? (room ?? grip?.room ?? roomUnderPoint(point)) : null,
    isRightButton: event.button === 2,
    hasMoved: false,
  };
  element.setPointerCapture(event.pointerId);
}

function continuePress(event, element) {
  if (press?.element !== element) return;
  const point = pointInStage(event);
  if (!press.hasMoved) {
    if (distanceBetween(point, press.point) < PRESS_MOVES_AFTER) return;
    press.hasMoved = true;
    if (press.room) takeRoom(press.room, press.point, { grip: press.grip, withMouse: press.withMouse });
    else stage.classList.add("turning");
  }
  if (drag?.kind === "room") dragRoom(point);
  else if (!press.room) turnCamera(press.turnBefore + (point.x - press.point.x) * 0.005);
}

function endPress(element, cancelled = false) {
  if (press?.element !== element) return false;
  const wasTap = !press.hasMoved && !press.isRightButton && !cancelled;
  press = null;
  stage.classList.remove("turning");
  if (drag?.kind === "room") letRoomGo(cancelled);
  return wasTap;
}

function attachRoomPress(label, room) {
  const name = label.firstElementChild;
  label.addEventListener("pointerdown", (event) => {
    if (event.button || name.isContentEditable) return;
    event.preventDefault();
    startPress(event, label, room);
  });
  label.addEventListener("pointermove", (event) => continuePress(event, label));
  label.addEventListener("pointercancel", () => endPress(label, true));
  label.addEventListener("pointerup", () => {
    if (!endPress(label)) return;
    if (isHome()) nameRoomOnLabel(room);
    else showRoom(room);
  });
  label.addEventListener("pointerenter", () => {
    if (isHome() && !drag) showRoomGrips(room);
  });
  label.addEventListener("pointerleave", () => {
    if (!drag && !name.isContentEditable) hideFloorLines();
  });
  label.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !name.isContentEditable) showRoom(room);
  });
}
