import { lowestBy } from "../core/collections";
import { clamp } from "../core/numbers";
import { TINY } from "./cells";
import { doorLine, positionAlongWall } from "./doors";
import { WALL_THICKNESS } from "./measures";
import { sharesLine, wallsOf, type Wall, type WallSpan } from "./room-geometry";
import type { Door, Floor, FloorPlan, Point, Room, Sensor, SensorPlace } from "./types";

export const FAR_AWAY = 99;
export const SENSOR_WALL_GAP = 0.05;
const SENSOR_CORNER_GAP = 0.14;
const SENSOR_DOOR_GAP = 0.09;
const SENSOR_HEIGHT = 1.45;

export interface WallSide extends Wall {
  pointAt(along: number, offset?: number): Point;
  alongOf(x: number, z: number): number;
  gapTo(x: number, z: number): number;
}

export const wallSidesOf = (room: Floor): WallSide[] =>
  wallsOf(room).map((wall) => ({
    ...wall,
    pointAt: (along, offset = 0) =>
      wall.horizontal
        ? [wall.from + along, wall.line + wall.nz * (WALL_THICKNESS + offset)]
        : [wall.line + wall.nx * (WALL_THICKNESS + offset), wall.from + along],
    alongOf: (x, z) => (wall.horizontal ? x : z) - wall.from,
    gapTo: (x, z) =>
      (wall.horizontal ? (z - wall.line) * wall.nz : (x - wall.line) * wall.nx) - WALL_THICKNESS,
  }));

export const doorsInWall = (doors: readonly Door[], wall: WallSpan) =>
  doors
    .filter(
      (door) =>
        sharesLine(doorLine(door), wall) &&
        positionAlongWall(door) > wall.from &&
        positionAlongWall(door) < wall.to,
    )
    .map((door) => ({ along: positionAlongWall(door) - wall.from, width: door.width }));

function distanceToSide(side: WallSide, x: number, z: number) {
  const along = side.alongOf(x, z);
  return Math.hypot(side.gapTo(x, z) + WALL_THICKNESS, Math.max(0, -along, along - side.length));
}

export function wallBehindSensor(room: Floor, sensor: SensorPlace) {
  const sides = wallSidesOf(room);
  const facing = sides.filter((side) => side.nx === sensor.nx && side.nz === sensor.nz);
  return lowestBy(facing.length ? facing : sides, (side) => distanceToSide(side, sensor.x, sensor.z))!;
}

export function distanceToWall(room: Floor, x: number, z: number, dx: number, dz: number) {
  let nearest = FAR_AWAY;
  for (const side of wallSidesOf(room)) {
    const approach = dx * side.nx + dz * side.nz;
    if (approach > -TINY) continue;
    const distance = -side.gapTo(x, z) / approach;
    const along = side.alongOf(x + dx * distance, z + dz * distance);
    const isHit = along > -WALL_THICKNESS && along < side.length + WALL_THICKNESS;
    if (distance > -TINY && distance < nearest && isHit) nearest = Math.max(0, distance);
  }
  return nearest;
}

export function sensorPlaceOn(
  doors: readonly Door[],
  side: WallSide,
  along: number,
  height: number,
): SensorPlace {
  let position = clamp(along, SENSOR_CORNER_GAP, side.length - SENSOR_CORNER_GAP);
  for (const door of doorsInWall(doors, side)) {
    const keepAway = door.width / 2 + SENSOR_DOOR_GAP;
    if (Math.abs(position - door.along) < keepAway)
      position = door.along + (position < door.along ? -keepAway : keepAway);
  }
  const [x, z] = side.pointAt(position, SENSOR_WALL_GAP);
  return { x, y: clamp(height, 0.2, 1.6), z, nx: side.nx, nz: side.nz };
}

export function keepSensorOnWall(doors: readonly Door[], room: Floor, sensor: Sensor) {
  const side = wallBehindSensor(room, sensor);
  Object.assign(sensor, sensorPlaceOn(doors, side, side.alongOf(sensor.x, sensor.z), sensor.y));
}

export function keepSensorsOnWalls({ rooms, doors }: FloorPlan) {
  for (const room of rooms) for (const sensor of room.sensors) keepSensorOnWall(doors, room, sensor);
}

export function freeSensorPlace(doors: readonly Door[], room: Room) {
  const places = wallSidesOf(room)
    .filter((side) => side.nx + side.nz > 0 && side.length > 0.8)
    .flatMap((side) =>
      [0.3, side.length - 0.3].map((along) => sensorPlaceOn(doors, side, along, SENSOR_HEIGHT)),
    );
  const isFree = (place: SensorPlace) =>
    !room.sensors.some((sensor) => Math.hypot(sensor.x - place.x, sensor.z - place.z) < 0.4);
  return places.find(isFree) ?? places[0];
}
