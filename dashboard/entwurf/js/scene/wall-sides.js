const FAR_AWAY = 99;
const SENSOR_WALL_GAP = 0.05;
const SENSOR_CORNER_GAP = 0.14;
const SENSOR_DOOR_GAP = 0.09;

const wallSidesOf = (room) =>
  wallsOf(room).map((wall) => ({
    ...wall,
    pointAt: (along, offset = 0) =>
      wall.horizontal
        ? [wall.from + along, wall.line + wall.nz * (WALL_THICKNESS + offset)]
        : [wall.line + wall.nx * (WALL_THICKNESS + offset), wall.from + along],
    alongOf: (x, z) => (wall.horizontal ? x : z) - wall.from,
    gapTo: (x, z) =>
      (wall.horizontal ? (z - wall.line) * wall.nz : (x - wall.line) * wall.nx) - WALL_THICKNESS,
  }));

const doorsInWall = (wall) =>
  doors
    .filter(
      (door) =>
        sharesLine(doorLine(door), wall) &&
        positionAlongWall(door) > wall.from &&
        positionAlongWall(door) < wall.to,
    )
    .map((door) => ({ along: positionAlongWall(door) - wall.from, width: door.width }));

function distanceToSide(side, x, z) {
  const along = side.alongOf(x, z);
  return Math.hypot(side.gapTo(x, z) + WALL_THICKNESS, Math.max(0, -along, along - side.length));
}

const closestSide = (sides, x, z) =>
  sides.reduce((a, b) => (distanceToSide(b, x, z) < distanceToSide(a, x, z) ? b : a));

function wallBehindSensor(room, sensor) {
  const sides = wallSidesOf(room);
  const facing = sides.filter((side) => side.nx === sensor.nx && side.nz === sensor.nz);
  return closestSide(facing.length ? facing : sides, sensor.x, sensor.z);
}

function distanceToWall(room, x, z, dx, dz) {
  let nearest = FAR_AWAY;
  for (const side of wallSidesOf(room)) {
    const approach = dx * side.nx + dz * side.nz;
    if (approach > -TINY) continue;
    const distance = -side.gapTo(x, z) / approach;
    const along = side.alongOf(x + dx * distance, z + dz * distance);
    const isHit = along > -WALL_THICKNESS && along < side.length + WALL_THICKNESS;
    if (distance > -TINY && distance < nearest && isHit) nearest = Math.max(0, distance);
  }
  return nearest;
}

function sensorPlaceOn(side, along, height) {
  let position = clamp(along, SENSOR_CORNER_GAP, side.length - SENSOR_CORNER_GAP);
  for (const door of doorsInWall(side)) {
    const keepAway = door.width / 2 + SENSOR_DOOR_GAP;
    if (Math.abs(position - door.along) < keepAway)
      position = door.along + (position < door.along ? -keepAway : keepAway);
  }
  const [x, z] = side.pointAt(position, SENSOR_WALL_GAP);
  return { x, y: clamp(height, 0.2, 1.6), z, nx: side.nx, nz: side.nz };
}

function keepSensorOnWall(room, sensor) {
  const side = wallBehindSensor(room, sensor);
  Object.assign(sensor, sensorPlaceOn(side, side.alongOf(sensor.x, sensor.z), sensor.y));
}

const keepSensorsOnWalls = () => {
  for (const room of rooms) for (const sensor of room.sensors) keepSensorOnWall(room, sensor);
};

function freeSensorPlace(room) {
  const places = wallSidesOf(room)
    .filter((side) => side.nx + side.nz > 0 && side.length > 0.8)
    .flatMap((side) => [0.3, side.length - 0.3].map((along) => sensorPlaceOn(side, along, 1.45)));
  const isFree = (place) =>
    !room.sensors.some((sensor) => Math.hypot(sensor.x - place.x, sensor.z - place.z) < 0.4);
  return places.find(isFree) ?? places[0];
}
