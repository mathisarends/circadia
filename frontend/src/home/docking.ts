import { roundToCentimeter } from "../core/numbers";
import { sortedStops } from "./cells";
import { facesEachOther, WALL_FOR_DOOR } from "./doors";
import { floorOf, outlineOf, roomsOverlap, wallsOf } from "./room-geometry";
import { snapToStops, WALL_SNAP } from "./snapping";
import type { Floor } from "./types";

const JOIN_SNAP = 0.9;

function sharedWallLength(a: Floor, b: Floor) {
  const overlaps = wallsOf(a).flatMap((wallA) =>
    wallsOf(b)
      .filter((wallB) => facesEachOther(wallA, wallB))
      .map((wallB) => Math.min(wallA.to, wallB.to) - Math.max(wallA.from, wallB.from)),
  );
  return Math.max(0, ...overlaps);
}

export function nearestFreePlace(
  rooms: readonly Floor[],
  room: Floor,
  x: number,
  z: number,
  { mustTouch = false } = {},
) {
  const others = rooms.filter((other) => other !== room);
  const neighbourWalls = others.flatMap(wallsOf);
  const outline = outlineOf(room);
  const fits = (placeX: number, placeZ: number) => {
    const placed = { ...floorOf(room), x: placeX, z: placeZ };
    return (
      !others.some((other) => roomsOverlap(placed, other)) &&
      (!mustTouch || others.some((other) => sharedWallLength(placed, other) >= WALL_FOR_DOOR))
    );
  };

  const dockingStops = (horizontal: boolean, axis: 0 | 1) => {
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
  const snap = (value: number, stops: number[]) =>
    snapToStops(
      value,
      stops.map((at) => ({ at, reach })),
    );

  const snappedX = snap(x, xs);
  const snappedZ = snap(z, zs);
  if (fits(snappedX, snappedZ)) return { x: roundToCentimeter(snappedX), z: roundToCentimeter(snappedZ) };

  let nearest = { x: snappedX, z: snappedZ };
  let shortest = Infinity;
  for (const placeX of [snappedX, ...xs])
    for (const placeZ of [snappedZ, ...zs]) {
      const distance = Math.hypot(placeX - x, placeZ - z);
      if (distance < shortest && fits(placeX, placeZ)) {
        shortest = distance;
        nearest = { x: roundToCentimeter(placeX), z: roundToCentimeter(placeZ) };
      }
    }
  return nearest;
}
