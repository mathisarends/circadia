const JOIN_SNAP = 0.9;

function nearestFreePlace(room, x, z, { mustTouch = false } = {}) {
  const others = rooms.filter((other) => other !== room);
  const neighbourWalls = others.flatMap(wallsOf);
  const outline = outlineOf(room);
  const placedAt = (px, pz) => ({ ...pick(room, FLOOR_KEYS), shape: room.shape, x: px, z: pz });
  const fits = (px, pz) => {
    const placed = placedAt(px, pz);
    return (
      !others.some((other) => roomsOverlap(placed, other)) &&
      (!mustTouch || others.some((other) => sharedWallLength(placed, other) >= WALL_FOR_DOOR))
    );
  };

  const dockingStops = (horizontal, axis) => {
    const ownLines = sortedStops(outline.map((point) => point[axis]));
    return sortedStops(
      neighbourWalls
        .filter((wall) => wall.horizontal === horizontal)
        .flatMap((wall) => ownLines.map((line) => wall.line - line)),
    );
  };
  const xs = dockingStops(false, 0);
  const zs = dockingStops(true, 1);
  const reach = mustTouch ? JOIN_SNAP : WALL_SNAP;
  const snap = (value, stops) =>
    snapToStops(
      value,
      stops.map((at) => ({ at, reach })),
    );

  const snappedX = snap(x, xs);
  const snappedZ = snap(z, zs);
  if (fits(snappedX, snappedZ)) return { x: roundToCentimeter(snappedX), z: roundToCentimeter(snappedZ) };

  let best = { x: snappedX, z: snappedZ };
  let shortest = Infinity;
  for (const px of [snappedX, ...xs])
    for (const pz of [snappedZ, ...zs]) {
      const distance = Math.hypot(px - x, pz - z);
      if (distance < shortest && fits(px, pz)) {
        shortest = distance;
        best = { x: roundToCentimeter(px), z: roundToCentimeter(pz) };
      }
    }
  return best;
}

function sharedWallLength(a, b) {
  const overlaps = wallsOf(a).flatMap((wallA) =>
    wallsOf(b)
      .filter((wallB) => facesEachOther(wallA, wallB))
      .map((wallB) => Math.min(wallA.to, wallB.to) - Math.max(wallA.from, wallB.from)),
  );
  return Math.max(0, ...overlaps);
}
