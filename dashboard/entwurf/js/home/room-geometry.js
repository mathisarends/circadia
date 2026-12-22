const TOUCHING = 0.02;
const FLOOR_KEYS = ["x", "z", "width", "depth", "shape"];

const outlineOf = (room) =>
  room.shape ?? [
    [0, 0],
    [room.width, 0],
    [room.width, room.depth],
    [0, room.depth],
  ];
const placedOutlineOf = (room) => outlineOf(room).map(([x, z]) => [room.x + x, room.z + z]);

const rectanglesByShape = new WeakMap();

function shapeRectangles(shape) {
  if (!rectanglesByShape.has(shape)) {
    const xs = sortedStops(shape.map(([x]) => x));
    const zs = sortedStops(shape.map(([, z]) => z));
    rectanglesByShape.set(shape, largestRectangles(cellsBetween(xs, zs, (x, z) => isInOutline(shape, x, z))));
  }
  return rectanglesByShape.get(shape);
}

function rectanglesOf(room) {
  if (!room.shape) return [pick(room, ["x", "z", "width", "depth"])];
  return shapeRectangles(room.shape).map((part) => ({ ...part, x: room.x + part.x, z: room.z + part.z }));
}

const mainRectangleOf = (room) => rectanglesOf(room)[0];

function wallsOf(room) {
  const outline = placedOutlineOf(room);
  return outline.map(([ax, az], index) => {
    const [bx, bz] = outline[(index + 1) % outline.length];
    const horizontal = Math.abs(az - bz) < TINY;
    return {
      index,
      horizontal,
      line: horizontal ? az : ax,
      from: horizontal ? Math.min(ax, bx) : Math.min(az, bz),
      to: horizontal ? Math.max(ax, bx) : Math.max(az, bz),
      length: Math.abs(horizontal ? bx - ax : bz - az),
      nx: horizontal ? 0 : Math.sign(az - bz),
      nz: horizontal ? Math.sign(bx - ax) : 0,
    };
  });
}

const wallEnds = (wall) =>
  wall.horizontal ? [wall.from, wall.line, wall.to, wall.line] : [wall.line, wall.from, wall.line, wall.to];

const pointOnWall = (wall, along) => (wall.horizontal ? [along, wall.line] : [wall.line, along]);

const sharesLine = (a, b) => a.horizontal === b.horizontal && Math.abs(a.line - b.line) < TOUCHING;

const contains = (room, x, z) =>
  rectanglesOf(room).some(
    (part) =>
      x >= part.x - 0.001 &&
      x <= part.x + part.width + 0.001 &&
      z >= part.z - 0.001 &&
      z <= part.z + part.depth + 0.001,
  );

const rectanglesOverlap = (a, b) =>
  a.x < b.x + b.width - TOUCHING &&
  b.x < a.x + a.width - TOUCHING &&
  a.z < b.z + b.depth - TOUCHING &&
  b.z < a.z + a.depth - TOUCHING;

const roomsOverlap = (a, b) =>
  rectanglesOf(a).some((partA) => rectanglesOf(b).some((partB) => rectanglesOverlap(partA, partB)));

function keepInside(room, x, z, gap) {
  const candidates = rectanglesOf(room).map((part) => {
    const gapX = Math.min(gap, part.width / 2);
    const gapZ = Math.min(gap, part.depth / 2);
    const nearestX = clamp(x, part.x + gapX, part.x + part.width - gapX);
    const nearestZ = clamp(z, part.z + gapZ, part.z + part.depth - gapZ);
    return { point: [nearestX, nearestZ], distance: Math.hypot(nearestX - x, nearestZ - z) };
  });
  return candidates.reduce((a, b) => (b.distance < a.distance ? b : a)).point;
}

function hasNeighbourBehind(room, wall) {
  const [x, z] = pointOnWall(wall, (wall.from + wall.to) / 2);
  return rooms.some((other) => other !== room && contains(other, x - wall.nx * 0.2, z - wall.nz * 0.2));
}
