import { isSame, pick, removeFrom } from "../core/collections";
import { doorLine, doorSpots, nearestDoorPlace, type DoorSpot } from "../home/doors";
import type { Undo } from "../home/home";
import { sharesLine } from "../home/room-geometry";
import type { Door, DoorPlace, Point } from "../home/types";
import { keepSensorsOnWalls } from "../home/wall-sides";
import type { Projection } from "../scene/projection";
import type { Studio } from "../studio/studio";
import type { Drag, ScreenPoint } from "./drag";

const DOOR_STEP = 0.1;
const ARROWS: Record<string, ScreenPoint> = {
  ArrowLeft: { x: -1, y: 0 },
  ArrowRight: { x: 1, y: 0 },
  ArrowUp: { x: 0, y: -1 },
  ArrowDown: { x: 0, y: 1 },
};

const placeOfDoor = (door: Door): DoorPlace => pick(door, ["x", "z", "horizontal", "width"]);

export function doorEndsOnScreen(projection: Projection, door: DoorPlace) {
  const half = door.width / 2;
  const [dx, dz] = door.horizontal ? [half, 0] : [0, half];
  return [
    projection.project(door.x - dx, 0, door.z - dz),
    projection.project(door.x + dx, 0, door.z + dz),
  ] as const;
}

interface DoorDragOptions {
  undo?: Undo;
  isNew?: boolean;
}

export class DoorDrag implements Drag {
  readonly kind = "door";
  isOut = false;
  private readonly spots: DoorSpot[];
  private readonly offset: Point;
  private readonly was: DoorPlace;
  private readonly undo: Undo;
  private readonly isNew: boolean;

  constructor(
    private readonly studio: Studio,
    private readonly projection: Projection,
    readonly door: Door,
    start: ScreenPoint,
    { undo = studio.home.remember(), isNew = false }: DoorDragOptions = {},
  ) {
    const [x, z] = projection.floorPointAt(start);
    this.spots = studio.arranging.reachableDoorSpots(studio.home.doors.filter((other) => other !== door));
    this.offset = isNew ? [0, 0] : [door.x - x, door.z - z];
    this.was = placeOfDoor(door);
    this.undo = undo;
    this.isNew = isNew;
    studio.navigation.chooseLamp(null);
    studio.navigation.highlight({ kind: "door-spots", spots: this.spots });
  }

  move(point: ScreenPoint) {
    this.isOut = this.studio.isInDropZone(point);
    this.studio.changed();
    if (this.isOut) return;
    const [x, z] = this.projection.floorPointAt(point);
    const wish = { x: x + this.offset[0], z: z + this.offset[1] };
    Object.assign(this.door, nearestDoorPlace(this.spots, wish, { snaps: true }));
  }

  end(isCancelled: boolean) {
    const { studio, door, isOut, isNew, undo } = this;
    const { home } = studio;
    studio.drag = null;
    studio.navigation.highlight(null);
    if (isCancelled || (isOut && isNew)) undo();
    else {
      if (isOut) removeFrom(home.doors, door);
      if (isOut || isNew || !isSame(this.was, placeOfDoor(door))) studio.addUndoStep(undo);
      keepSensorsOnWalls(home);
    }
    studio.save();
  }
}

export function nudgeDoor(studio: Studio, projection: Projection, door: Door, key: string) {
  const { home } = studio;
  const [from, to] = doorEndsOnScreen(projection, door);
  const arrow = ARROWS[key];
  const direction = Math.sign(Math.round((to.x - from.x) * arrow.x + (to.y - from.y) * arrow.y));
  const others = home.doors.filter((other) => other !== door);
  const spots = doorSpots(home, others).filter((spot) => sharesLine(spot, doorLine(door)));
  const wish = placeOfDoor(door);
  wish[door.horizontal ? "x" : "z"] += direction * DOOR_STEP;
  const place = nearestDoorPlace(spots, wish);
  if (!direction || !place) return;
  studio.addUndoStep(home.remember());
  Object.assign(door, place);
  keepSensorsOnWalls(home);
  studio.save();
}
