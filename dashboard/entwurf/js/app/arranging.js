const DEVICE_PLACE_KEYS = ["kind", "x", "y", "z", "nx", "nz"];

let copiedRoom = null;

function finishArranging() {
  renderTray();
  refresh();
  saveHome();
}

function rememberHome() {
  const roomStates = rooms.map((room) => ({
    room,
    was: pick(room, [...FLOOR_KEYS, "name", "present", "wantsDoor"]),
    lamps: room.lamps.map((lamp) => [lamp, deviceData(lamp)]),
    sensors: room.sensors.map((sensor) => [sensor, deviceData(sensor)]),
  }));
  const doorStates = doors.map((door) => [door, copy(door)]);
  const spareDevices = [...spare];
  const bringBack = (states) => states.map(([thing, was]) => Object.assign(thing, was));
  return () => {
    replaceAll(spare, spareDevices);
    replaceAll(doors, bringBack(doorStates));
    replaceAll(
      rooms,
      roomStates.map(({ room, was, lamps, sensors }) =>
        Object.assign(room, was, { lamps: bringBack(lamps), sensors: bringBack(sensors) }),
      ),
    );
    if (!rooms.includes(view.room)) {
      view.room = rooms[0];
      if (!isHome()) showHome();
    }
    syncScene();
    fitHomeInView();
    renderTray();
  };
}

function freeRoomName(base) {
  const isTaken = (name) => rooms.some((room) => room.name === name);
  let name = base;
  for (let number = 2; isTaken(name); number++) name = `${base} ${number}`;
  return name;
}

function lightsForNewRoom(phases, model, lightsKey) {
  const lightIn = (room, phaseId) => roomLight(room[lightsKey][phaseId], room);
  return Object.fromEntries(
    phases.map(({ id }) => {
      const light = model ? lightIn(model, id) : averageLight(litRooms().map((room) => lightIn(room, id)));
      return [id, shifted(light, 0, 0)];
    }),
  );
}

function newRoom(model = null) {
  return {
    ...emptyRoom(),
    ...(model ? pick(model, ["type", "viewAngle", "width", "depth", "shape"]) : { width: 3, depth: 3 }),
    id: newId("raum"),
    name: freeRoomName(model ? model.name.replace(/ \d+$/, "") : "Raum"),
    x: 0,
    z: 0,
    applied: lightsForNewRoom(schedule.applied, model, "applied"),
    draft: lightsForNewRoom(schedule.draft, model, "draft"),
    wantsDoor: true,
  };
}

function addRoom(room, x, z) {
  undoSteps.push(rememberHome());
  Object.assign(room, nearestFreePlace(room, x, z, { mustTouch: true }));
  rooms.push(room);
  giveMissingDoors();
  keepSensorsOnWalls();
  syncScene();
  fitHomeInView();
  finishArranging();
}

function addRoomNear(room, floorPoint, neighbour) {
  if (!isHome()) showHome();
  if (floorPoint) addRoom(room, floorPoint[0] - room.width / 2, floorPoint[1] - room.depth / 2);
  else addRoom(room, neighbour.x + neighbour.width, neighbour.z);
}

function addEmptyRoom(floorPoint = null) {
  const room = newRoom();
  addRoomNear(room, floorPoint, rightmostRoom());
  nameRoomOnLabel(room);
}

function copyRoom() {
  const room = isHome() ? thingsUnderMouse().room : view.room;
  if (!room) return;
  copiedRoom = room;
  flashRoom(room);
}

function pasteRoom() {
  if (!copiedRoom || drag) return;
  const neighbour = rooms.includes(copiedRoom) ? copiedRoom : rightmostRoom();
  addRoomNear(newRoom(copiedRoom), floorUnderMouse(), neighbour);
}

function dropRoom(room) {
  for (const door of doorsOf(room)) {
    for (const neighbour of roomsBeside(door)) neighbour.wantsDoor = true;
    removeFrom(doors, door);
  }
  spare.push(...devicesOf(room));
  Object.assign(room, { lamps: [], sensors: [] });
  removeFrom(rooms, room);
  if (room.present) {
    room.present = false;
    hall().present = true;
  }
  if (view.room === room) view.room = rooms[0];
}

function removeRoom(room) {
  if (!room || rooms.length < 2 || drag) return;
  const undo = rememberHome();
  if (!isHome()) showHome();
  dropRoom(room);
  undoSteps.push(undo);
  syncScene();
  fitHomeInView();
  finishArranging();
}

function addDoor(floorPoint = null) {
  const wish = floorPoint && { x: floorPoint[0], z: floorPoint[1] };
  const place = wish
    ? nearestDoorPlace(reachableDoorSpots(), wish, { snaps: true })
    : mostUsefulDoorPlace(isHome() ? null : view.room);
  if (!place) return null;
  undoSteps.push(rememberHome());
  const door = { id: newId("tuer"), ...place };
  doors.push(door);
  keepSensorsOnWalls();
  syncScene();
  finishArranging();
  doorMarks.get(door).firstElementChild.focus({ preventScroll: true });
  return door;
}

function removeDoor(door) {
  undoSteps.push(rememberHome());
  removeFrom(doors, door);
  syncScene();
  hideFloorLines();
  finishArranging();
}

function takeOutOfRoom(device) {
  removeFrom(deviceListIn(roomOf(device), device), device);
  if (isLamp(device)) {
    removeLampModel(device);
    removeLampMark(device);
  } else {
    removeSensorModel(device);
    removeSensorMark(device);
  }
}

function putIntoRoom(device, room, place) {
  const before = roomOf(device);
  if (before && before !== room) takeOutOfRoom(device);
  Object.assign(device, place);
  removeFrom(spare, device);
  if (before !== room) deviceListIn(room, device).push(device);
  else if (isLamp(device) && lampModels.get(device).kind !== device.kind) rebuildLampModel(room, device);
  if (isLamp(device)) syncLamps();
  else syncSensors();
  wakeScene();
}

function stowDevice(device) {
  if (!roomOf(device)) return;
  takeOutOfRoom(device);
  spare.push(device);
  if (view.lamp === device) view.lamp = null;
  if (view.hoveredLamp === device) view.hoveredLamp = null;
  wakeScene();
}

function undoForDevice(device) {
  const room = roomOf(device);
  const place = pick(device, DEVICE_PLACE_KEYS);
  return () => (room ? putIntoRoom(device, room, place) : stowDevice(device));
}

function removeDevice(device) {
  undoSteps.push(undoForDevice(device));
  stowDevice(device);
  finishArranging();
}

function changeLampKind(lamp) {
  undoSteps.push(undoForDevice(lamp));
  const next = (LAMP_KIND_ORDER.indexOf(lamp.kind) + 1) % LAMP_KIND_ORDER.length;
  lamp.kind = LAMP_KIND_ORDER[next];
  rebuildLampModel(roomOf(lamp), lamp);
  finishArranging();
}

function placeSpareDevice(device) {
  const room = isHome() ? occupiedRoom() : view.room;
  const area = mainRectangleOf(room);
  const middle = { x: area.x + area.width / 2, z: area.z + area.depth / 2 };
  putIntoRoom(device, room, isLamp(device) ? middle : freeSensorPlace(room));
}
