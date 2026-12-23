import { placedOutlineOf } from "./room-geometry";
import type { Floor, SensorPlace } from "./types";
import { distanceToWall, SENSOR_WALL_GAP } from "./wall-sides";

export const SENSOR_REACH = 3.6;
export const SENSOR_TILT = 0.35;
const HALF_ANGLE = Math.PI / 3;
const STEEPEST = Math.tan(Math.PI / 3);
const RAYS = 60;
const BESIDE_CORNER = [-0.03, -0.001, 0.001, 0.03];

export type SpacePoint = [x: number, y: number, z: number];

export interface SeenFloorStrip {
  near: SpacePoint;
  far: SpacePoint;
}

export const facingAngle = ({ nx, nz }: SensorPlace) => Math.atan2(nx, nz);

export function lensOf(sensor: SensorPlace): SpacePoint {
  const forward = SENSOR_WALL_GAP * Math.cos(SENSOR_TILT);
  return [
    sensor.x + sensor.nx * forward,
    sensor.y - SENSOR_WALL_GAP * Math.sin(SENSOR_TILT),
    sensor.z + sensor.nz * forward,
  ];
}

function viewingAngles(room: Floor, sensor: SensorPlace) {
  const [lensX, , lensZ] = lensOf(sensor);
  const angles = Array.from(
    { length: RAYS + 1 },
    (_, index) => -HALF_ANGLE + (index / RAYS) * 2 * HALF_ANGLE,
  );
  if (room.shape)
    for (const [x, z] of placedOutlineOf(room)) {
      const turn = Math.atan2(x - lensX, z - lensZ) - facingAngle(sensor);
      const toCorner = Math.atan2(Math.sin(turn), Math.cos(turn));
      for (const offset of BESIDE_CORNER)
        if (Math.abs(toCorner + offset) < HALF_ANGLE) angles.push(toCorner + offset);
    }
  return angles.sort((a, b) => a - b);
}

export function seenFloorStrips(room: Floor, sensor: SensorPlace, height: number) {
  const [lensX, lensY, lensZ] = lensOf(sensor);
  const nearest = lensY / STEEPEST;
  const farthest = Math.sqrt(SENSOR_REACH ** 2 - lensY ** 2);
  return viewingAngles(room, sensor).map((turn): SeenFloorStrip | null => {
    const dx = Math.sin(facingAngle(sensor) + turn);
    const dz = Math.cos(facingAngle(sensor) + turn);
    const end = Math.min(farthest, distanceToWall(room, lensX, lensZ, dx, dz));
    if (end <= nearest) return null;
    const floorPoint = (distance: number): SpacePoint => [
      lensX + dx * distance,
      height,
      lensZ + dz * distance,
    ];
    return { near: floorPoint(nearest), far: floorPoint(end) };
  });
}

export function sensorSees(room: Floor, sensor: SensorPlace, x: number, z: number) {
  const dx = x - sensor.x;
  const dz = z - sensor.z;
  const distance = Math.hypot(dx, dz);
  if (distance > SENSOR_REACH) return false;
  if (distance < 0.05) return true;
  const isInFront = (dx * sensor.nx + dz * sensor.nz) / distance >= Math.cos(HALF_ANGLE);
  const freeWay = distanceToWall(room, sensor.x, sensor.z, dx / distance, dz / distance);
  return isInFront && freeWay >= distance - 0.05;
}
