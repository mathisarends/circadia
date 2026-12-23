import { highestBy, isSame } from "../core/collections";
import { roundToCentimeter, sum } from "../core/numbers";
import {
  cellArea,
  cellsBetween,
  connectedParts,
  filledArea,
  largestRectangles,
  outlineAround,
  sortedStops,
  TINY,
  type CellPosition,
  type Cells,
} from "./cells";
import { areaOf, isInOutline, isInRectangle, rectangleBetween, turnsInward } from "./outline";
import { placedOutlineOf, rectanglesOf, wallsOf } from "./room-geometry";
import { snapToStops, WALL_SNAP } from "./snapping";
import type { Floor, Outline, Point, Rectangle } from "./types";

const SHORTEST_WALL = 0.3;
const NARROWEST_ROOM = 0.9;
const OWN_WALL_SNAP = 0.2;

export interface WallOrCorner {
  index: number;
  isCorner: boolean;
}

export type Reshaper = (x: number, z: number) => Floor | null;
type Puller = (target: Point) => Cells | null;

const inwardNormal = ([ax, az]: Point, [bx, bz]: Point): Point => [Math.sign(az - bz), Math.sign(bx - ax)];

function cellsAlong(
  outline: Outline,
  rectangles: Rectangle[],
  isInside: (x: number, z: number) => boolean,
): Cells {
  const xs = [...outline.map(([x]) => x), ...rectangles.flatMap((part) => [part.x, part.x + part.width])];
  const zs = [...outline.map(([, z]) => z), ...rectangles.flatMap((part) => [part.z, part.z + part.depth])];
  return cellsBetween(sortedStops(xs), sortedStops(zs), isInside);
}

function wallPuller(outline: Outline, index: number): Puller {
  const count = outline.length;
  const start = outline[index];
  const end = outline[(index + 1) % count];
  const [nx, nz] = inwardNormal(start, end);
  const depthOf = ([x, z]: Point) => (x - start[0]) * nx + (z - start[1]) * nz;
  const alongOf = ([x, z]: Point) => (nx ? z : x);
  const low = Math.min(alongOf(start), alongOf(end));
  const high = Math.max(alongOf(start), alongOf(end));

  const strip = (from: number, to: number) =>
    nx
      ? rectangleBetween([start[0] + nx * from, low], [start[0] + nx * to, high])
      : rectangleBetween([low, start[1] + nz * from], [high, start[1] + nz * to]);

  const oppositeDepths = outline
    .map((point, position): [Point, Point] => [point, outline[(position + 1) % count]])
    .filter(([a, b]) => Math.abs(depthOf(a) - depthOf(b)) < TINY && depthOf(a) > TINY)
    .filter(([a, b]) => {
      const overlapStart = Math.max(low, Math.min(alongOf(a), alongOf(b)));
      const overlapEnd = Math.min(high, Math.max(alongOf(a), alongOf(b)));
      return overlapEnd - overlapStart > TINY;
    })
    .map(([a]) => depthOf(a));
  const oppositeWall = Math.min(...oppositeDepths);
  const wing = Math.min(depthOf(outline.at(index - 1)!), depthOf(outline[(index + 2) % count]));
  const isWingEnd = wing > TINY && wing < oppositeWall - TINY;

  const moveWing = (depth: number) => {
    const before = strip(0, wing);
    const after = strip(Math.min(depth, wing), Math.max(depth, wing));
    return cellsAlong(
      outline,
      [before, after],
      (x, z) => (isInOutline(outline, x, z) && !isInRectangle(before, x, z)) || isInRectangle(after, x, z),
    );
  };
  const growBy = (added: Rectangle) =>
    cellsAlong(outline, [added], (x, z) => isInOutline(outline, x, z) || isInRectangle(added, x, z));
  const cutOff = (removed: Rectangle) =>
    cellsAlong(outline, [removed], (x, z) => isInOutline(outline, x, z) && !isInRectangle(removed, x, z));

  return (target) => {
    const depth = depthOf(target);
    if (isWingEnd) return moveWing(depth);
    return depth < 0 ? growBy(strip(depth, 0)) : cutOff(strip(0, Math.min(depth, oppositeWall)));
  };
}

function innerCornerPuller(outline: Outline, index: number): Puller {
  const before = outline.at(index - 1)!;
  const corner = outline[index];
  const after = outline[(index + 1) % outline.length];
  const opposite: Point =
    Math.abs(before[1] - corner[1]) < TINY ? [before[0], after[1]] : [after[0], before[1]];
  const oldNotch = rectangleBetween(corner, opposite);
  return (target) => {
    const newNotch = rectangleBetween(target, opposite);
    return cellsAlong(outline, [oldNotch, newNotch], (x, z) => {
      const wasNotch = isInRectangle(oldNotch, x, z);
      const isNotch = isInRectangle(newNotch, x, z);
      return wasNotch ? !isNotch : isInOutline(outline, x, z) && !isNotch;
    });
  };
}

function outerCornerPuller(outline: Outline, index: number): Puller {
  const count = outline.length;
  const before = outline.at(index - 1)!;
  const corner = outline[index];
  const after = outline[(index + 1) % count];
  const firstNormal = inwardNormal(before, corner);
  const secondNormal = inwardNormal(corner, after);
  const depthOf = (target: Point, [nx, nz]: Point) =>
    (target[0] - corner[0]) * nx + (target[1] - corner[1]) * nz;
  const ignoreTinyCut = (depth: number) => (depth > 0 && depth < SHORTEST_WALL ? 0 : depth);

  const biteOut = (target: Point) => {
    const bite = rectangleBetween(corner, target);
    return cellsAlong(outline, [bite], (x, z) => isInOutline(outline, x, z) && !isInRectangle(bite, x, z));
  };

  const moveBothWalls = (firstDepth: number, secondDepth: number) => {
    const target: Point = [
      corner[0] + firstNormal[0] * firstDepth + secondNormal[0] * secondDepth,
      corner[1] + firstNormal[1] * firstDepth + secondNormal[1] * secondDepth,
    ];
    const moved = outline.map(([x, z]): Point => [x, z]);
    const isUpright = Math.abs(before[0] - corner[0]) < TINY;
    moved[index] = target;
    moved.at(isUpright ? index - 1 : (index + 1) % count)![0] = target[0];
    moved.at(isUpright ? (index + 1) % count : index - 1)![1] = target[1];

    const isTurnedOver = moved.some((point, position) => {
      const next = (position + 1) % count;
      return !isSame(inwardNormal(point, moved[next]), inwardNormal(outline[position], outline[next]));
    });
    if (isTurnedOver) return null;
    const cells = cellsAlong(moved, [], (x, z) => isInOutline(moved, x, z));
    return Math.abs(filledArea(cells) - areaOf(moved)) < 0.001 ? cells : null;
  };

  return (target) => {
    const firstDepth = depthOf(target, firstNormal);
    const secondDepth = depthOf(target, secondNormal);
    const goesInside = Math.min(firstDepth, secondDepth) >= SHORTEST_WALL - TINY;
    return goesInside
      ? biteOut(target)
      : moveBothWalls(ignoreTinyCut(firstDepth), ignoreTinyCut(secondDepth));
  };
}

function cornerPuller(outline: Outline, index: number) {
  const isInner = turnsInward(outline.at(index - 1)!, outline[index], outline[(index + 1) % outline.length]);
  return isInner ? innerCornerPuller(outline, index) : outerCornerPuller(outline, index);
}

const isWideEnough = (part: Rectangle) =>
  part.width >= NARROWEST_ROOM - TINY && part.depth >= NARROWEST_ROOM - TINY;

function flowAround(cells: Cells, outline: Outline, others: readonly Floor[]) {
  const taken = others.flatMap(rectanglesOf);
  const xs = sortedStops([...cells.xs, ...taken.flatMap((part) => [part.x, part.x + part.width])]);
  const zs = sortedStops([...cells.zs, ...taken.flatMap((part) => [part.z, part.z + part.depth])]);
  const cellIndex = (stops: number[], value: number) =>
    value > stops[0] && value < stops.at(-1)! ? stops.findLastIndex((stop) => stop <= value) : -1;

  const free = cellsBetween(
    xs,
    zs,
    (x, z) =>
      cells.has(cellIndex(cells.xs, x), cellIndex(cells.zs, z)) &&
      !taken.some((part) => isInRectangle(part, x, z)),
  );
  const wideParts = largestRectangles(free).filter(isWideEnough);
  const usable = cellsBetween(xs, zs, (x, z) => wideParts.some((part) => isInRectangle(part, x, z)));

  const overlapWithRoom = (part: CellPosition[]) =>
    sum(
      part.map(([column, row]) => {
        const x = (xs[column] + xs[column + 1]) / 2;
        const z = (zs[row] + zs[row + 1]) / 2;
        return isInOutline(outline, x, z) ? cellArea(usable, column, row) : 0;
      }),
    );
  const mainPart = highestBy(connectedParts(usable), overlapWithRoom);
  if (!mainPart) return null;
  const kept = new Set(mainPart.map(String));
  const has = (column: number, row: number) => kept.has(`${column},${row}`);
  return outlineAround({
    xs,
    zs,
    rows: usable.rows.map((row, rowIndex) => row.map((_, column) => has(column, rowIndex))),
    has,
  });
}

function floorFromOutline(outline: Outline): Floor {
  const x = Math.min(...outline.map((point) => point[0]));
  const z = Math.min(...outline.map((point) => point[1]));
  const topLeft = Math.min(...outline.filter((point) => point[1] === z).map((point) => point[0]));
  const first = outline.findIndex((point) => point[1] === z && point[0] === topLeft);
  const ordered = [...outline.slice(first), ...outline.slice(0, first)];
  const relative = ordered.map((point): Point => [
    roundToCentimeter(point[0] - x),
    roundToCentimeter(point[1] - z),
  ]);
  return {
    x: roundToCentimeter(x),
    z: roundToCentimeter(z),
    width: Math.max(...relative.map((point) => point[0])),
    depth: Math.max(...relative.map((point) => point[1])),
    shape: relative.length === 4 ? null : relative,
  };
}

function hasTinyWall(outline: Outline) {
  return outline.some(([x, z], index) => {
    const [nextX, nextZ] = outline[(index + 1) % outline.length];
    return Math.abs(x - nextX) + Math.abs(z - nextZ) < SHORTEST_WALL - TINY;
  });
}

export function createReshaper(rooms: readonly Floor[], room: Floor, grip: WallOrCorner): Reshaper {
  const outline = placedOutlineOf(room);
  const others = rooms.filter((other) => other !== room);
  const pull = grip.isCorner ? cornerPuller(outline, grip.index) : wallPuller(outline, grip.index);
  const held = grip.isCorner
    ? [outline[grip.index]]
    : [outline[grip.index], outline[(grip.index + 1) % outline.length]];

  const stopsOnAxis = (axis: 0 | 1) => {
    const neighbourLines = others
      .flatMap(wallsOf)
      .filter((wall) => wall.horizontal === (axis === 1))
      .map((wall) => ({ at: wall.line, reach: WALL_SNAP }));
    const ownLines = outline
      .map((point) => point[axis])
      .filter((value) => !held.some((point) => Math.abs(point[axis] - value) < TINY))
      .map((value) => ({ at: value, reach: OWN_WALL_SNAP }));
    return [...neighbourLines, ...ownLines];
  };
  const stopsX = stopsOnAxis(0);
  const stopsZ = stopsOnAxis(1);

  return (x, z) => {
    const cells = pull([snapToStops(x, stopsX), snapToStops(z, stopsZ)]);
    const reshaped = cells && flowAround(cells, outline, others);
    if (!reshaped || hasTinyWall(reshaped)) return null;
    const floor = floorFromOutline(reshaped);
    return rectanglesOf(floor).every(isWideEnough) ? floor : null;
  };
}
