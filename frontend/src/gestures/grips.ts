import { lowestBy } from "../core/collections";
import { clamp, sum } from "../core/numbers";
import type { WallOrCorner } from "../home/reshaping";
import { contains, placedOutlineOf, wallEnds, wallsOf } from "../home/room-geometry";
import type { Room } from "../home/types";
import type { Projection } from "../scene/projection";
import { distanceBetween, type ScreenPoint } from "./drag";

export const MOUSE_REACH = 9;
export const FINGER_REACH = 15;
const CORNER_REACH_FACTOR = 1.7;
const RESIZE_CURSORS = ["ew-resize", "nwse-resize", "ns-resize", "nesw-resize"];

export interface Grip extends WallOrCorner {
  room: Room;
  x: number;
  z: number;
}

type GripAtDistance = Grip & { distance: number };

export function roomUnder(projection: Projection, rooms: readonly Room[], point: ScreenPoint) {
  const [x, z] = projection.floorPointAt(point);
  return rooms.find((room) => contains(room, x, z)) ?? null;
}

function closestWithin(grips: GripAtDistance[], reach: number): Grip | null {
  const near = grips.filter(({ distance }) => distance < reach);
  return lowestBy(near, ({ distance }) => distance) ?? null;
}

const cornersOf = (projection: Projection, room: Room, point: ScreenPoint) =>
  placedOutlineOf(room).map(([x, z], index): GripAtDistance => {
    const distance = distanceBetween(point, projection.project(x, 0, z));
    return { room, index, isCorner: true, x, z, distance };
  });

const wallGripsOf = (projection: Projection, room: Room, point: ScreenPoint) =>
  wallsOf(room).map((wall): GripAtDistance => {
    const [[x0, z0], [x1, z1]] = wallEnds(wall);
    const a = projection.project(x0, 0, z0);
    const b = projection.project(x1, 0, z1);
    const lengthSquared = (b.x - a.x) ** 2 + (b.y - a.y) ** 2;
    const along = (point.x - a.x) * (b.x - a.x) + (point.y - a.y) * (b.y - a.y);
    const share = clamp(along / lengthSquared, 0, 1);
    const nearest = { x: a.x + share * (b.x - a.x), y: a.y + share * (b.y - a.y) };
    return {
      room,
      index: wall.index,
      isCorner: false,
      x: x0 + share * (x1 - x0),
      z: z0 + share * (z1 - z0),
      distance: distanceBetween(point, nearest),
    };
  });

export function gripNear(projection: Projection, rooms: readonly Room[], point: ScreenPoint, reach: number) {
  const roomBelow = roomUnder(projection, rooms, point);
  const candidates = roomBelow ? [roomBelow] : rooms;
  const corners = candidates.flatMap((room) => cornersOf(projection, room, point));
  const walls = candidates.flatMap((room) => wallGripsOf(projection, room, point));
  return closestWithin(corners, reach * CORNER_REACH_FACTOR) ?? closestWithin(walls, reach);
}

export function resizeCursor(projection: Projection, { room, index, isCorner, x, z }: Grip) {
  const walls = wallsOf(room);
  const held = isCorner ? [walls[index], walls.at(index - 1)!] : [walls[index]];
  const from = projection.project(x, 0, z);
  const to = projection.project(
    x + sum(held.map((wall) => wall.nx)) * 0.3,
    0,
    z + sum(held.map((wall) => wall.nz)) * 0.3,
  );
  const eighth = Math.round(((Math.atan2(to.y - from.y, to.x - from.x) + Math.PI) / Math.PI) * 4);
  return RESIZE_CURSORS[eighth % 4];
}
