import { lowestBy, pick } from "../core/collections";
import { clamp } from "../core/numbers";
import { cellsBetween, largestRectangles, sortedStops, TINY } from "./cells";
import { isInOutline } from "./outline";
import type { Floor, Outline, Point, Rectangle } from "./types";

const TOUCHING = 0.02;

export interface WallLine {
  horizontal: boolean;
  line: number;
}

export interface WallSpan extends WallLine {
  from: number;
  to: number;
}

export interface Wall extends WallSpan {
  index: number;
  length: number;
  nx: number;
  nz: number;
}

export const floorOf = (room: Floor): Floor => pick(room, ["x", "z", "width", "depth", "shape"]);

export const outlineOf = (room: Floor): Outline =>
  room.shape ?? [
    [0, 0],
    [room.width, 0],
    [room.width, room.depth],
    [0, room.depth],
  ];

export const placedOutlineOf = (room: Floor) =>
  outlineOf(room).map(([x, z]): Point => [room.x + x, room.z + z]);

const rectanglesByShape = new WeakMap<Outline, Rectangle[]>();

function shapeRectangles(shape: Outline) {
  const known = rectanglesByShape.get(shape);
  if (known) return known;
  const xs = sortedStops(shape.map(([x]) => x));
  const zs = sortedStops(shape.map(([, z]) => z));
  const rectangles = largestRectangles(cellsBetween(xs, zs, (x, z) => isInOutline(shape, x, z)));
  rectanglesByShape.set(shape, rectangles);
  return rectangles;
}

export function rectanglesOf(room: Floor): Rectangle[] {
  if (!room.shape) return [pick(room, ["x", "z", "width", "depth"])];
  return shapeRectangles(room.shape).map((part) => ({ ...part, x: room.x + part.x, z: room.z + part.z }));
}

export const mainRectangleOf = (room: Floor) => rectanglesOf(room)[0];

export const middleOf = ({ x, z, width, depth }: Rectangle): Point => [x + width / 2, z + depth / 2];

export function wallsOf(room: Floor): Wall[] {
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

export const pointOnWall = (wall: WallLine, along: number): Point =>
  wall.horizontal ? [along, wall.line] : [wall.line, along];

export const wallEnds = (wall: WallSpan): [from: Point, to: Point] => [
  pointOnWall(wall, wall.from),
  pointOnWall(wall, wall.to),
];

export const sharesLine = (a: WallLine, b: WallLine) =>
  a.horizontal === b.horizontal && Math.abs(a.line - b.line) < TOUCHING;

export const isInPart = (part: Rectangle, x: number, z: number) =>
  x >= part.x - 0.001 &&
  x <= part.x + part.width + 0.001 &&
  z >= part.z - 0.001 &&
  z <= part.z + part.depth + 0.001;

export const contains = (room: Floor, x: number, z: number) =>
  rectanglesOf(room).some((part) => isInPart(part, x, z));

const rectanglesOverlap = (a: Rectangle, b: Rectangle) =>
  a.x < b.x + b.width - TOUCHING &&
  b.x < a.x + a.width - TOUCHING &&
  a.z < b.z + b.depth - TOUCHING &&
  b.z < a.z + a.depth - TOUCHING;

export const roomsOverlap = (a: Floor, b: Floor) =>
  rectanglesOf(a).some((partA) => rectanglesOf(b).some((partB) => rectanglesOverlap(partA, partB)));

export function keepInside(room: Floor, x: number, z: number, gap: number): Point {
  const nearestPoints = rectanglesOf(room).map((part): Point => {
    const gapX = Math.min(gap, part.width / 2);
    const gapZ = Math.min(gap, part.depth / 2);
    return [
      clamp(x, part.x + gapX, part.x + part.width - gapX),
      clamp(z, part.z + gapZ, part.z + part.depth - gapZ),
    ];
  });
  return lowestBy(nearestPoints, ([nearestX, nearestZ]) => Math.hypot(nearestX - x, nearestZ - z))!;
}

export function hasNeighbourBehind(rooms: readonly Floor[], room: Floor, wall: Wall) {
  const [x, z] = pointOnWall(wall, (wall.from + wall.to) / 2);
  return rooms.some((other) => other !== room && contains(other, x - wall.nx * 0.2, z - wall.nz * 0.2));
}
