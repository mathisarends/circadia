const DOOR_WIDTH = 0.9;
const NARROWEST_DOOR = 0.6;
const DOOR_MARGIN = 0.1;
const WALL_FOR_DOOR = DOOR_WIDTH + 2 * DOOR_MARGIN - TINY;
const DOOR_MIDDLE_SNAP = 0.12;
const OTHER_DIRECTION_PENALTY = 0.6;

const facesEachOther = (a, b) => sharesLine(a, b) && a.nx + a.nz === -(b.nx + b.nz);

function uncovered(from, to, blocks) {
  const free = [];
  let start = from;
  for (const block of [...blocks].sort((a, b) => a.from - b.from)) {
    if (block.from > start) free.push({ from: start, to: Math.min(block.from, to) });
    start = Math.max(start, block.to);
  }
  if (to > start) free.push({ from: start, to });
  return free;
}

function wallStretches() {
  const walls = rooms.flatMap((room) => wallsOf(room).map((wall) => ({ ...wall, room })));
  return walls.flatMap((wall) => {
    const shared = walls
      .filter((other) => other.room !== wall.room && facesEachOther(wall, other))
      .map((other) => ({
        from: Math.max(wall.from, other.from),
        to: Math.min(wall.to, other.to),
        behind: other.room,
      }))
      .filter(({ from, to }) => to > from + TINY);
    const inner = shared.filter(({ behind }) => rooms.indexOf(wall.room) < rooms.indexOf(behind));
    const outer = uncovered(wall.from, wall.to, shared).map((stretch) => ({ ...stretch, behind: null }));
    return [...inner, ...outer].map(({ from, to, behind }) => ({
      horizontal: wall.horizontal,
      line: wall.line,
      from,
      to,
      middle: (from + to) / 2,
      rooms: behind ? [wall.room, behind] : [wall.room],
    }));
  });
}

const positionAlongWall = (door) => (door.horizontal ? door.x : door.z);
const doorLine = (door) => ({ horizontal: door.horizontal, line: door.horizontal ? door.z : door.x });

function doorSpots(takenBy = doors) {
  return wallStretches().flatMap((stretch) => {
    const blocks = takenBy
      .filter((door) => sharesLine(doorLine(door), stretch))
      .map((door) => ({
        from: positionAlongWall(door) - door.width / 2 - DOOR_MARGIN,
        to: positionAlongWall(door) + door.width / 2 + DOOR_MARGIN,
      }));
    return uncovered(stretch.from + DOOR_MARGIN, stretch.to - DOOR_MARGIN, blocks)
      .filter(({ from, to }) => to - from >= NARROWEST_DOOR - TINY)
      .map(({ from, to }) => ({ ...stretch, from, to }));
  });
}

function placeInSpot(spot, along) {
  const width = Math.min(DOOR_WIDTH, spot.to - spot.from);
  const [x, z] = pointOnWall(spot, clamp(along, spot.from + width / 2, spot.to - width / 2));
  return { x: roundToMillimeter(x), z: roundToMillimeter(z), horizontal: spot.horizontal, width };
}

const middleOfSpot = (spot) => placeInSpot(spot, clamp(spot.middle, spot.from, spot.to));

function snapAlong(spot, along) {
  return Math.abs(along - spot.middle) < DOOR_MIDDLE_SNAP ? spot.middle : roundToTenCentimeters(along);
}

function nearestDoorPlace(spots, { x, z, horizontal }, { snaps = false } = {}) {
  const candidates = spots.map((spot) => {
    const along = spot.horizontal ? x : z;
    const place = placeInSpot(spot, snaps ? snapAlong(spot, along) : along);
    const turned = horizontal !== undefined && horizontal !== spot.horizontal;
    const distance = Math.hypot(place.x - x, place.z - z) + (turned ? OTHER_DIRECTION_PENALTY : 0);
    return { place, distance };
  });
  if (!candidates.length) return null;
  return candidates.reduce((a, b) => (b.distance < a.distance ? b : a)).place;
}

function roomsBeside(door) {
  const [dx, dz] = door.horizontal ? [0, 0.1] : [0.1, 0];
  const before = rooms.find((room) => contains(room, door.x - dx, door.z - dz));
  const after = rooms.find((room) => contains(room, door.x + dx, door.z + dz));
  return [before, after].filter(Boolean);
}

const isOutsideDoor = (door) => roomsBeside(door).length === 1;
const doorsOf = (room) => doors.filter((door) => roomsBeside(door).includes(room));
const areConnected = (a, b) => doorsOf(a).some((door) => roomsBeside(door).includes(b));
const entrance = () => doors.find(isOutsideDoor);

function hall() {
  const door = entrance();
  return (door && roomsBeside(door)[0]) ?? rooms.find((room) => room.type === "flur") ?? rooms[0];
}

function wayInside(door) {
  const [room] = roomsBeside(door);
  const [dx, dz] = door.horizontal ? [0, 1] : [1, 0];
  return contains(room, door.x + dx * 0.1, door.z + dz * 0.1) ? [dx, dz] : [-dx, -dz];
}

const rememberDoors = () => doors.map((door) => ({ door, was: copy(door), beside: roomsBeside(door) }));

function letDoorsFollow(remembered, movedRoom, dx, dz) {
  const wishes = remembered.map(({ door, was, beside }) => {
    const moves = beside.includes(movedRoom);
    return { door, beside, wish: { ...was, x: was.x + (moves ? dx : 0), z: was.z + (moves ? dz : 0) } };
  });
  const place = ({ door, wish }, spots) => {
    const found = nearestDoorPlace(spots, wish);
    if (found) doors.push(Object.assign(door, found));
    return Boolean(found);
  };
  const keepsItsRooms = (entry) =>
    place(
      entry,
      doorSpots().filter((spot) => same(roomIds(spot.rooms), roomIds(entry.beside))),
    );
  const findsNewNeighbour = (entry) =>
    place(
      entry,
      doorSpots().filter(
        (spot) => spot.rooms.length === 2 && spot.rooms.includes(movedRoom) && !areConnected(...spot.rooms),
      ),
    );

  replaceAll(doors, []);
  const homeless = wishes.filter((entry) => !keepsItsRooms(entry));
  for (const entry of homeless)
    if (entry.beside.length === 2 && entry.beside.includes(movedRoom)) findsNewNeighbour(entry);
}

const roomIds = (list) => list.map((room) => room.id).sort();

function noteLostDoors(remembered) {
  for (const { door, beside } of remembered)
    if (!doors.includes(door)) for (const room of beside) room.wantsDoor = true;
}

function suggestedDoorPlace(room) {
  const spots = doorSpots().filter((spot) => spot.rooms.length === 2 && spot.rooms.includes(room));
  const main = hall();
  const rank = (spot) => (spot.rooms.includes(main) ? 100 : 0) + spot.to - spot.from;
  return spots.length ? middleOfSpot(spots.reduce((a, b) => (rank(b) > rank(a) ? b : a))) : null;
}

function giveMissingDoors() {
  for (const room of rooms.filter((candidate) => candidate.wantsDoor)) {
    if (!doorsOf(room).length) {
      const place = suggestedDoorPlace(room);
      if (!place) continue;
      doors.push({ id: newId("tuer"), ...place });
    }
    room.wantsDoor = false;
  }
}

function mostUsefulDoorPlace(room) {
  const spots = doorSpots().filter((spot) => !room || spot.rooms.includes(room));
  const rank = (spot) => {
    const connectsNewly = spot.rooms.length === 2 && !areConnected(...spot.rooms);
    return (connectsNewly ? 200 : 0) + (spot.rooms.length === 2 ? 0 : 100) + spot.to - spot.from;
  };
  return spots.length ? middleOfSpot(spots.reduce((a, b) => (rank(b) > rank(a) ? b : a))) : null;
}
