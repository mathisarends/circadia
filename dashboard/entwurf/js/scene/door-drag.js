const DOOR_STEP = 0.1;

const reachableDoorSpots = (takenBy) =>
  doorSpots(takenBy).filter((spot) => isHome() || spot.rooms.includes(view.room));

function takeDoor(door, point, { undo = rememberHome(), isNew = false } = {}) {
  const [x, z] = floorPointAt(point);
  const spots = reachableDoorSpots(doors.filter((other) => other !== door));
  stopFilm();
  stopFlight();
  chooseLamp(null);
  drag = {
    kind: "door",
    door,
    undo,
    isNew,
    isOut: false,
    offset: isNew ? [0, 0] : [door.x - x, door.z - z],
    was: copy(door),
    spots,
  };
  marks.classList.add("busy");
  doorMarks.get(door).classList.add("held");
  openDropzone("Löschen");
  showDoorSpots(spots);
}

function dragDoor(point) {
  const { door, offset, spots } = drag;
  const [x, z] = floorPointAt(point);
  updateDropzone(point);
  doorMarks.get(door).classList.toggle("gone", drag.isOut);
  if (drag.isOut) return;
  const place = nearestDoorPlace(spots, { x: x + offset[0], z: z + offset[1] }, { snaps: true });
  if (!place) return;
  Object.assign(door, place);
  seatDoor(door);
  shapeAllRooms();
  wakeScene();
}

function letDoorGo(cancelled) {
  const { door, undo, isNew, isOut, was } = drag;
  drag = null;
  marks.classList.remove("busy");
  doorMarks.get(door).classList.remove("held", "gone");
  closeDropzone();
  hideFloorLines();
  if (cancelled || (isOut && isNew)) undo();
  else {
    if (isOut) removeFrom(doors, door);
    if (isOut || isNew || !same(was, door)) undoSteps.push(undo);
    keepSensorsOnWalls();
  }
  syncScene();
  finishArranging();
}

function nudgeDoor(door, key) {
  const [arrowX, arrowY] = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[
    key
  ];
  const [[ax, ay], [bx, by]] = doorEndsOnStage(door);
  const direction = Math.sign(Math.round((bx - ax) * arrowX + (by - ay) * arrowY));
  const spots = doorSpots(doors.filter((other) => other !== door)).filter((spot) =>
    sharesLine(spot, doorLine(door)),
  );
  const wish = copy(door);
  wish[door.horizontal ? "x" : "z"] += direction * DOOR_STEP;
  const place = nearestDoorPlace(spots, wish);
  if (!direction || !place) return;
  const undo = rememberHome();
  Object.assign(door, place);
  undoSteps.push(undo);
  keepSensorsOnWalls();
  syncScene();
  finishArranging();
}

function makeDoorMovable(bar, door) {
  makeDraggable(bar, {
    onPress: () => bar.focus({ preventScroll: true }),
    onStart: (start) => takeDoor(door, start),
    onMove: dragDoor,
    onEnd: letDoorGo,
    onTap: () => {},
  });
  bar.addEventListener("keydown", (event) => {
    if (!event.key.startsWith("Arrow")) return;
    event.preventDefault();
    nudgeDoor(door, event.key);
  });
}
