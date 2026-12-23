import { doorLine, doorSpots, positionAlongWall, roomsBeside } from "../../src/home/doors";
import { roomsOverlap, sharesLine } from "../../src/home/room-geometry";
import type { Door, FloorPlan } from "../../src/home/types";

const TOLERANCE = 0.002;

export const roomsAreApart = ({ rooms }: FloorPlan) =>
  rooms.every((room, index) => rooms.slice(index + 1).every((other) => !roomsOverlap(room, other)));

function doorFits(plan: FloorPlan, door: Door) {
  const others = plan.doors.filter((other) => other !== door);
  const at = positionAlongWall(door);
  return doorSpots(plan, others).some(
    (spot) =>
      sharesLine(spot, doorLine(door)) &&
      at - door.width / 2 >= spot.from - TOLERANCE &&
      at + door.width / 2 <= spot.to + TOLERANCE,
  );
}

export const misfitDoors = (plan: FloorPlan) =>
  plan.doors.filter((door) => !roomsBeside(plan.rooms, door).length || !doorFits(plan, door));

export const isSoundPlan = (plan: FloorPlan) => roomsAreApart(plan) && !misfitDoors(plan).length;
