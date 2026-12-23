import { freeId, highestBy, lowestBy } from "../core/collections";
import { clamp, roundToMillimeter, roundToTenCentimeters } from "../core/numbers";
import { TINY } from "./cells";
import {
  contains,
  pointOnWall,
  sharesLine,
  wallsOf,
  type Wall,
  type WallLine,
  type WallSpan,
} from "./room-geometry";
import type { Door, DoorPlace, FloorPlan, Point, Room } from "./types";

const DOOR_WIDTH = 0.9;
const NARROWEST_DOOR = 0.6;
const DOOR_MARGIN = 0.1;
const DOOR_MIDDLE_SNAP = 0.12;
const OTHER_DIRECTION_PENALTY = 0.6;
export const WALL_FOR_DOOR = DOOR_WIDTH + 2 * DOOR_MARGIN - TINY;

interface Stretch {
  from: number;
  to: number;
}

export interface DoorSpot extends WallSpan {
  middle: number;
  rooms: Room[];
}

export interface DoorWish {
  x: number;
  z: number;
  horizontal?: boolean;
}

export const facesEachOther = (a: Wall, b: Wall) => sharesLine(a, b) && a.nx + a.nz === -(b.nx + b.nz);

function uncovered(from: number, to: number, blocks: readonly Stretch[]) {
  const free: Stretch[] = [];
  let start = from;
  for (const block of [...blocks].sort((a, b) => a.from - b.from)) {
    if (block.from > start) free.push({ from: start, to: Math.min(block.from, to) });
    start = Math.max(start, block.to);
  }
  if (to > start) free.push({ from: start, to });
  return free;
}

function wallStretches(rooms: Room[]): DoorSpot[] {
  const walls = rooms.flatMap((room) => wallsOf(room).map((wall) => ({ ...wall, room })));
  return walls.flatMap((wall) => {
    const shared = walls
      .filter((other) => other.room !== wall.room && facesEachOther(wall, other))
      .map((other) => ({
        from: Math.max(wall.from, other.from),
        to: Math.min(wall.to, other.to),
        rooms: [wall.room, other.room],
      }))
      .filter(({ from, to }) => to > from + TINY);
    const inner = shared.filter(({ rooms: [own, behind] }) => rooms.indexOf(own) < rooms.indexOf(behind));
    const outer = uncovered(wall.from, wall.to, shared).map((stretch) => ({
      ...stretch,
      rooms: [wall.room],
    }));
    return [...inner, ...outer].map((stretch) => ({
      ...stretch,
      horizontal: wall.horizontal,
      line: wall.line,
      middle: (stretch.from + stretch.to) / 2,
    }));
  });
}

export const positionAlongWall = (door: DoorPlace) => (door.horizontal ? door.x : door.z);

export const doorLine = (door: DoorPlace): WallLine => ({
  horizontal: door.horizontal,
  line: door.horizontal ? door.z : door.x,
});

export function doorSpots(plan: FloorPlan, takenBy: readonly DoorPlace[] = plan.doors): DoorSpot[] {
  return wallStretches(plan.rooms).flatMap((stretch) => {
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

function placeInSpot(spot: DoorSpot, along: number): DoorPlace {
  const width = Math.min(DOOR_WIDTH, spot.to - spot.from);
  const [x, z] = pointOnWall(spot, clamp(along, spot.from + width / 2, spot.to - width / 2));
  return { x: roundToMillimeter(x), z: roundToMillimeter(z), horizontal: spot.horizontal, width };
}

const snapAlong = (spot: DoorSpot, along: number) =>
  Math.abs(along - spot.middle) < DOOR_MIDDLE_SNAP ? spot.middle : roundToTenCentimeters(along);

export function nearestDoorPlace(
  spots: readonly DoorSpot[],
  { x, z, horizontal }: DoorWish,
  { snaps = false } = {},
): DoorPlace | null {
  const places = spots.map((spot) => {
    const along = spot.horizontal ? x : z;
    return placeInSpot(spot, snaps ? snapAlong(spot, along) : along);
  });
  const distanceTo = (place: DoorPlace) => {
    const isTurned = horizontal !== undefined && horizontal !== place.horizontal;
    return Math.hypot(place.x - x, place.z - z) + (isTurned ? OTHER_DIRECTION_PENALTY : 0);
  };
  return lowestBy(places, distanceTo) ?? null;
}

export function roomsBeside(rooms: readonly Room[], door: DoorPlace): Room[] {
  const [dx, dz] = door.horizontal ? [0, 0.1] : [0.1, 0];
  const before = rooms.find((room) => contains(room, door.x - dx, door.z - dz));
  const after = rooms.find((room) => contains(room, door.x + dx, door.z + dz));
  return [before, after].filter((room) => room !== undefined);
}

export const doorsOf = ({ rooms, doors }: FloorPlan, room: Room) =>
  doors.filter((door) => roomsBeside(rooms, door).includes(room));

export const areConnected = (plan: FloorPlan, a: Room, b: Room) =>
  doorsOf(plan, a).some((door) => roomsBeside(plan.rooms, door).includes(b));

export const entranceOf = ({ rooms, doors }: FloorPlan) =>
  doors.find((door) => roomsBeside(rooms, door).length === 1);

export function hallOf(plan: FloorPlan): Room {
  const entrance = entranceOf(plan);
  const behindEntrance = entrance && roomsBeside(plan.rooms, entrance)[0];
  return behindEntrance ?? plan.rooms.find((room) => room.type === "flur") ?? plan.rooms[0];
}

export function wayInside(rooms: readonly Room[], door: DoorPlace): Point {
  const [room] = roomsBeside(rooms, door);
  const [dx, dz] = door.horizontal ? [0, 1] : [1, 0];
  return contains(room, door.x + dx * 0.1, door.z + dz * 0.1) ? [dx, dz] : [-dx, -dz];
}

const lengthOf = (spot: DoorSpot) => spot.to - spot.from;

function newDoorIn({ doors }: FloorPlan, spot: DoorSpot | undefined): Door | null {
  if (!spot) return null;
  return { id: freeId("tuer", doors), ...placeInSpot(spot, clamp(spot.middle, spot.from, spot.to)) };
}

function suggestedDoor(plan: FloorPlan, room: Room) {
  const spots = doorSpots(plan).filter((spot) => spot.rooms.length === 2 && spot.rooms.includes(room));
  const hall = hallOf(plan);
  return newDoorIn(
    plan,
    highestBy(spots, (spot) => (spot.rooms.includes(hall) ? 100 : 0) + lengthOf(spot)),
  );
}

export function giveMissingDoors(plan: FloorPlan) {
  for (const room of plan.rooms.filter(({ wantsDoor }) => wantsDoor)) {
    if (!doorsOf(plan, room).length) {
      const door = suggestedDoor(plan, room);
      if (!door) continue;
      plan.doors.push(door);
    }
    room.wantsDoor = false;
  }
}

export function mostUsefulDoor(plan: FloorPlan, room: Room | null) {
  const spots = doorSpots(plan).filter((spot) => !room || spot.rooms.includes(room));
  const usefulness = ({ rooms: [first, second] }: DoorSpot) => {
    if (!second) return 100;
    return areConnected(plan, first, second) ? 0 : 200;
  };
  return newDoorIn(
    plan,
    highestBy(spots, (spot) => usefulness(spot) + lengthOf(spot)),
  );
}
