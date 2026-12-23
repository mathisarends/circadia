import { lowestBy } from "../core/collections";
import type { Undo } from "../home/home";
import { LAMP_HEIGHTS, LAMP_WALL_GAP, WALL_HEIGHT } from "../home/measures";
import { contains, isInPart, keepInside, middleOf, rectanglesOf } from "../home/room-geometry";
import { isLamp, type Device, type Lamp, type Point, type Room, type Sensor } from "../home/types";
import {
  FAR_AWAY,
  SENSOR_WALL_GAP,
  sensorPlaceOn,
  wallBehindSensor,
  wallSidesOf,
  type WallSide,
} from "../home/wall-sides";
import type { Projection, Ray } from "../scene/projection";
import type { Studio } from "../studio/studio";
import { distanceBetween, type Drag, type ScreenPoint } from "./drag";

const LAMP_MIDDLE_SNAP = 0.07;
const NUDGE = 0.1;
const NUDGES: Record<string, Point> = {
  ArrowLeft: [-NUDGE, 0],
  ArrowRight: [NUDGE, 0],
  ArrowUp: [0, -NUDGE],
  ArrowDown: [0, NUDGE],
};

interface RoomSide {
  room: Room;
  side: WallSide;
}

const carryHeightOf = (lamp: Lamp) => (lamp.kind === "ceiling" ? LAMP_HEIGHTS.ceiling : 0);

const anchorOf = (projection: Projection, device: Device) =>
  projection.project(device.x, isLamp(device) ? carryHeightOf(device) : device.y, device.z);

const roomSidesOf = (room: Room): RoomSide[] => wallSidesOf(room).map((side) => ({ room, side }));

const snapToMiddle = (value: number, middle: number) =>
  Math.abs(value - middle) < LAMP_MIDDLE_SNAP ? middle : value;

function hitOnSide(side: WallSide, { origin, direction }: Ray) {
  const approach = direction.x * side.nx + direction.z * side.nz;
  const distance = (SENSOR_WALL_GAP - side.gapTo(origin.x, origin.z)) / approach;
  return {
    distance,
    facesViewer: approach < -0.001,
    height: origin.y + direction.y * distance,
    along: side.alongOf(origin.x + direction.x * distance, origin.z + direction.z * distance),
  };
}

interface DeviceDragOptions {
  undo?: Undo;
  isNew?: boolean;
}

export class DeviceDrag implements Drag {
  readonly kind = "device";
  isOut = false;
  private readonly offset: ScreenPoint;
  private readonly undo: Undo;
  private readonly isNew: boolean;

  constructor(
    private readonly studio: Studio,
    private readonly projection: Projection,
    readonly device: Device,
    start: ScreenPoint,
    { undo = studio.home.remember(), isNew = false }: DeviceDragOptions = {},
  ) {
    const anchor = anchorOf(projection, device);
    const grabbed = isNew ? this.visibleMiddle : start;
    this.offset = { x: anchor.x - grabbed.x, y: anchor.y - grabbed.y };
    this.undo = undo;
    this.isNew = isNew;
  }

  move(point: ScreenPoint) {
    this.isOut = this.studio.isInDropZone(point);
    if (!this.isOut) this.carryTo({ x: point.x + this.offset.x, y: point.y + this.offset.y });
    this.studio.changed();
  }

  end() {
    const { studio, device, isOut, isNew } = this;
    studio.drag = null;
    if (isOut) studio.arranging.stowDevice(device);
    else if (isNew) studio.blink(device);
    if (!(isOut && isNew)) studio.addUndoStep(this.undo);
    studio.save();
  }

  private get visibleMiddle() {
    const { device, projection } = this;
    if (isLamp(device)) return projection.project(device.x, LAMP_HEIGHTS[device.kind], device.z);
    return anchorOf(projection, device);
  }

  private get reachableRooms() {
    const { home, view, isAtHome } = this.studio;
    const { device } = this;
    if (isLamp(device)) return home.rooms.filter(({ id }) => id === device.roomId);
    return isAtHome ? home.rooms : [view.room];
  }

  private carryTo(point: ScreenPoint) {
    if (isLamp(this.device)) this.carryLamp(this.device, point);
    else this.carrySensor(this.device, point);
  }

  private carryLamp(lamp: Lamp, point: ScreenPoint) {
    const { home } = this.studio;
    const [x, z] = this.projection.pointAtHeight(point, carryHeightOf(lamp));
    const room = this.reachableRooms.find((candidate) => contains(candidate, x, z)) ?? home.roomOf(lamp)!;
    [lamp.x, lamp.z] = keepInside(room, x, z, LAMP_WALL_GAP);
    if (lamp.kind !== "ceiling") return;
    const area = rectanglesOf(room).find((part) => isInPart(part, lamp.x, lamp.z))!;
    const [middleX, middleZ] = middleOf(area);
    lamp.x = snapToMiddle(lamp.x, middleX);
    lamp.z = snapToMiddle(lamp.z, middleZ);
  }

  private carrySensor(sensor: Sensor, point: ScreenPoint) {
    const ray = this.projection.rayThrough(point);
    const sides = this.reachableRooms.flatMap(roomSidesOf);
    const floorDistance = -ray.origin.y / ray.direction.y;
    const [floorX, floorZ] = this.projection.floorPointAt(point);
    const roomBelow = this.reachableRooms.find((room) => contains(room, floorX, floorZ));

    const hit = this.placeHitBy(sides, ray);
    const floorIsCloser = roomBelow && floorDistance < (hit?.distance ?? Infinity);
    const found =
      hit && !floorIsCloser ? hit : this.placeNearest(roomBelow ? roomSidesOf(roomBelow) : sides, ray, point);
    if (!found) return;
    this.studio.home.moveDeviceTo(sensor, found.room);
    Object.assign(sensor, found.place);
  }

  private placeHitBy(sides: RoomSide[], ray: Ray) {
    const hits = sides
      .map(({ room, side }) => ({ room, side, ...hitOnSide(side, ray) }))
      .filter(
        ({ side, distance, facesViewer, height, along }) =>
          facesViewer &&
          distance > 0 &&
          height > 0 &&
          height < WALL_HEIGHT + 0.1 &&
          along > 0 &&
          along < side.length,
      );
    const closest = lowestBy(hits, ({ distance }) => distance);
    if (!closest) return null;
    const { room, side, along, height, distance } = closest;
    return { room, distance, place: sensorPlaceOn(this.studio.home.doors, side, along, height) };
  }

  private placeNearest(sides: RoomSide[], ray: Ray, point: ScreenPoint) {
    const places = sides
      .map(({ room, side }) => ({ room, side, ...hitOnSide(side, ray) }))
      .filter(({ distance }) => distance > 0 && distance < FAR_AWAY)
      .map(({ room, side, along, height }) => ({
        room,
        place: sensorPlaceOn(this.studio.home.doors, side, along, height),
      }));
    return lowestBy(places, ({ place }) =>
      distanceBetween(this.projection.project(place.x, place.y, place.z), point),
    );
  }
}

export function nudgeDevice(studio: Studio, device: Device, key: string) {
  const { home } = studio;
  const [dx, dy] = NUDGES[key];
  const room = home.roomOf(device)!;
  studio.addUndoStep(home.remember());
  if (isLamp(device)) [device.x, device.z] = keepInside(room, device.x + dx, device.z + dy, LAMP_WALL_GAP);
  else {
    const side = wallBehindSensor(room, device);
    const along = side.alongOf(device.x, device.z) + dx;
    Object.assign(device, sensorPlaceOn(home.doors, side, along, device.y - dy));
  }
  studio.save();
}
