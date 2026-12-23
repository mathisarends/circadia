import { sum } from "../core/numbers";
import type { Outline, Point, Rectangle } from "./types";

export function areaOf(outline: Outline) {
  const doubled = outline.map(([x, z], index) => {
    const [nextX, nextZ] = outline[(index + 1) % outline.length];
    return x * nextZ - nextX * z;
  });
  return Math.abs(sum(doubled)) / 2;
}

export function isInOutline(outline: Outline, x: number, z: number) {
  let isInside = false;
  outline.forEach(([ax, az], index) => {
    const [bx, bz] = outline[(index + 1) % outline.length];
    if (az > z !== bz > z && x < ax + ((z - az) * (bx - ax)) / (bz - az)) isInside = !isInside;
  });
  return isInside;
}

export const isInRectangle = (rectangle: Rectangle, x: number, z: number) =>
  x > rectangle.x &&
  x < rectangle.x + rectangle.width &&
  z > rectangle.z &&
  z < rectangle.z + rectangle.depth;

export const rectangleBetween = ([ax, az]: Point, [bx, bz]: Point): Rectangle => ({
  x: Math.min(ax, bx),
  z: Math.min(az, bz),
  width: Math.abs(bx - ax),
  depth: Math.abs(bz - az),
});

export const turnsInward = ([ax, az]: Point, [x, z]: Point, [bx, bz]: Point) =>
  (x - ax) * (bz - z) - (z - az) * (bx - x) < 0;
