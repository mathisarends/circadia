import { isSame } from "../core/collections";
import { letDoorsFollow, noteLostDoors, rememberDoors, type RememberedDoor } from "../home/door-following";
import { giveMissingDoors } from "../home/doors";
import { nearestFreePlace } from "../home/docking";
import { sensorPlaceOf, type Undo } from "../home/home";
import { LAMP_WALL_GAP } from "../home/measures";
import { createReshaper, type Reshaper } from "../home/reshaping";
import { floorOf, keepInside } from "../home/room-geometry";
import type { Floor, Lamp, Point, Room, Sensor, SensorPlace } from "../home/types";
import { keepSensorOnWall, keepSensorsOnWalls } from "../home/wall-sides";
import type { Projection } from "../scene/projection";
import type { Studio } from "../studio/studio";
import type { Drag, ScreenPoint } from "./drag";
import type { Grip } from "./grips";

interface RoomDragOptions {
  grip?: Grip | null;
  isNew?: boolean;
  isNamedAfterwards?: boolean;
}

export class RoomDrag implements Drag {
  readonly kind = "room";
  readonly grip: Grip | null;
  isOut = false;
  private readonly reshape: Reshaper | null;
  private readonly undo: Undo;
  private readonly isNew: boolean;
  private readonly isNamedAfterwards: boolean;
  private readonly from: Point;
  private readonly floorBefore: Floor;
  private readonly lampsBefore: [Lamp, Point][];
  private readonly sensorsBefore: [Sensor, SensorPlace][];
  private readonly doorsBefore: RememberedDoor[];

  constructor(
    private readonly studio: Studio,
    private readonly projection: Projection,
    readonly room: Room,
    start: ScreenPoint,
    { grip = null, isNew = false, isNamedAfterwards = false }: RoomDragOptions = {},
  ) {
    const { home } = studio;
    this.grip = grip;
    this.isNew = isNew;
    this.isNamedAfterwards = isNamedAfterwards;
    this.undo = home.remember();
    this.from = projection.floorPointAt(start);
    this.floorBefore = floorOf(room);
    if (isNew) this.bringIn();
    this.reshape = grip && createReshaper(home.rooms, room, grip);
    this.lampsBefore = room.lamps.map((lamp) => [lamp, [lamp.x, lamp.z]]);
    this.sensorsBefore = room.sensors.map((sensor) => [sensor, sensorPlaceOf(sensor)]);
    this.doorsBefore = rememberDoors(home);
    studio.navigation.chooseLamp(null);
  }

  move(point: ScreenPoint) {
    const [x, z] = this.projection.floorPointAt(point);
    const dx = x - this.from[0];
    const dz = z - this.from[1];
    if (this.grip) this.pullGrip(this.grip, dx, dz);
    else this.push(point, dx, dz);
    this.studio.changed();
  }

  end(isCancelled: boolean) {
    const { studio, room, isNew, isOut, undo } = this;
    const { home, navigation, arranging } = studio;
    studio.drag = null;
    navigation.highlight(null);
    if (isCancelled || (isOut && isNew)) undo();
    else {
      if (isOut || isNew || !isSame(this.floorBefore, floorOf(room))) studio.addUndoStep(undo);
      noteLostDoors(home, this.doorsBefore);
      if (isOut) arranging.dropRoom(room);
      giveMissingDoors(home);
      keepSensorsOnWalls(home);
    }
    studio.save();
    if (this.isNamedAfterwards && !isOut && !isCancelled) navigation.startRenaming(room);
  }

  private bringIn() {
    const { home } = this.studio;
    const { room, from, floorBefore } = this;
    floorBefore.x = from[0] - room.width / 2;
    floorBefore.z = from[1] - room.depth / 2;
    Object.assign(room, nearestFreePlace(home.rooms, room, floorBefore.x, floorBefore.z));
    home.rooms.push(room);
  }

  private pullGrip(grip: Grip, dx: number, dz: number) {
    const floor = this.reshape?.(grip.x + dx, grip.z + dz);
    if (floor) this.changeFloor(floor);
    this.studio.navigation.highlight({ kind: "grips", room: this.room });
  }

  private push(point: ScreenPoint, dx: number, dz: number) {
    const { home, navigation } = this.studio;
    const { room, floorBefore } = this;
    this.isOut = home.rooms.length > 1 && this.studio.isInDropZone(point);
    if (this.isOut) return navigation.highlight(null);
    this.changeFloor({
      ...floorBefore,
      ...nearestFreePlace(home.rooms, room, floorBefore.x + dx, floorBefore.z + dz),
    });
    navigation.highlight({ kind: "alignment", room });
  }

  private changeFloor(floor: Floor) {
    const { home } = this.studio;
    const { room, floorBefore } = this;
    if (isSame(floor, floorOf(room))) return;
    Object.assign(room, floor);
    const isOnlyMoved =
      floor.width === floorBefore.width &&
      floor.depth === floorBefore.depth &&
      isSame(floor.shape, floorBefore.shape);
    const dx = isOnlyMoved ? floor.x - floorBefore.x : 0;
    const dz = isOnlyMoved ? floor.z - floorBefore.z : 0;
    letDoorsFollow(home, this.doorsBefore, room, dx, dz);
    for (const [lamp, [x, z]] of this.lampsBefore)
      [lamp.x, lamp.z] = isOnlyMoved ? [x + dx, z + dz] : keepInside(room, x, z, LAMP_WALL_GAP);
    for (const [sensor, { y, nx, nz, ...place }] of this.sensorsBefore) {
      Object.assign(sensor, { x: place.x + dx, y, z: place.z + dz, nx, nz });
      if (!isOnlyMoved) keepSensorOnWall(home.doors, room, sensor);
    }
  }
}
