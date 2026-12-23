import { isSame, pick } from "../core/collections";
import { areConnected, doorSpots, nearestDoorPlace, roomsBeside, type DoorSpot } from "./doors";
import type { Door, DoorPlace, FloorPlan, Room } from "./types";

export interface RememberedDoor {
  door: Door;
  was: DoorPlace;
  beside: Room[];
}

export const rememberDoors = ({ rooms, doors }: FloorPlan): RememberedDoor[] =>
  doors.map((door) => ({
    door,
    was: pick(door, ["x", "z", "horizontal", "width"]),
    beside: roomsBeside(rooms, door),
  }));

const roomIds = (rooms: readonly Room[]) => rooms.map(({ id }) => id).sort();

export function letDoorsFollow(
  plan: FloorPlan,
  remembered: readonly RememberedDoor[],
  movedRoom: Room,
  dx: number,
  dz: number,
) {
  const placeAgain = (
    { door, was, beside }: RememberedDoor,
    isPossible: (spot: DoorSpot) => boolean,
  ): boolean => {
    const isMoving = beside.includes(movedRoom);
    const wish = { ...was, x: was.x + (isMoving ? dx : 0), z: was.z + (isMoving ? dz : 0) };
    const place = nearestDoorPlace(doorSpots(plan).filter(isPossible), wish);
    if (place) plan.doors.push(Object.assign(door, place));
    return place !== null;
  };
  const keepsItsRooms = (entry: RememberedDoor) =>
    placeAgain(entry, (spot) => isSame(roomIds(spot.rooms), roomIds(entry.beside)));
  const findNewNeighbour = (entry: RememberedDoor) =>
    placeAgain(
      entry,
      ({ rooms }) =>
        rooms.length === 2 && rooms.includes(movedRoom) && !areConnected(plan, rooms[0], rooms[1]),
    );

  plan.doors = [];
  const homeless = remembered.filter((entry) => !keepsItsRooms(entry));
  for (const entry of homeless)
    if (entry.beside.length === 2 && entry.beside.includes(movedRoom)) findNewNeighbour(entry);
}

export function noteLostDoors(plan: FloorPlan, remembered: readonly RememberedDoor[]) {
  for (const { door, beside } of remembered)
    if (!plan.doors.includes(door)) for (const room of beside) room.wantsDoor = true;
}
