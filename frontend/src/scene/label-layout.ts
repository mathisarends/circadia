import { clamp } from "../core/numbers";
import { WALL_HEIGHT } from "../home/measures";
import { hasNeighbourBehind, mainRectangleOf, middleOf, pointOnWall, wallsOf } from "../home/room-geometry";
import type { Room } from "../home/types";
import type { CameraRig } from "./camera-rig";

const LABEL_GAP = 4;
const SCREEN_EDGE = 10;
const HIGHEST_AT_HOME = 14;
const HIGHEST_IN_ROOM = 78;
const ROOM_FOR_PHASE_RING = 60;
const ROOM_FOR_BIN = 50;
const MOST_MOVES = 4;

export interface Size {
  width: number;
  height: number;
}

export interface Box extends Size {
  x: number;
  y: number;
}

type LabelSide = "above" | "below" | "middle";

const OFFSET_BY_SIDE: Record<LabelSide, (height: number) => number> = {
  above: (height) => -height - 6,
  below: () => 8,
  middle: (height) => -height / 2,
};

function labelAnchor(rooms: readonly Room[], room: Room, [viewX, viewZ]: CameraRig["viewDirection"]) {
  const freeWalls = wallsOf(room)
    .filter((wall) => !hasNeighbourBehind(rooms, room, wall))
    .map((wall) => ({ wall, facesViewer: -wall.nx * viewX - wall.nz * viewZ }))
    .sort((a, b) => b.facesViewer - a.facesViewer || b.wall.length - a.wall.length);
  const front = freeWalls.find(({ facesViewer }) => facesViewer > 0.5);
  const back = freeWalls.findLast(({ facesViewer }) => facesViewer < -0.5);
  const chosen = front ?? back ?? freeWalls.at(0);
  if (!chosen) {
    const [x, z] = middleOf(mainRectangleOf(room));
    return { x, z, side: "middle" as LabelSide };
  }
  const [x, z] = pointOnWall(chosen.wall, (chosen.wall.from + chosen.wall.to) / 2);
  const side: LabelSide = chosen.facesViewer < 0 ? "above" : "below";
  return { x, z, side };
}

const boxesTouch = (a: Box, b: Box) =>
  a.x < b.x + b.width + LABEL_GAP &&
  b.x < a.x + a.width + LABEL_GAP &&
  a.y < b.y + b.height + LABEL_GAP &&
  b.y < a.y + a.height + LABEL_GAP;

function moveBelowOthers(box: Box, taken: readonly Box[]) {
  for (let round = 0; round < MOST_MOVES; round++) {
    const other = taken.find((candidate) => boxesTouch(box, candidate));
    if (!other) return;
    box.y = other.y + other.height + LABEL_GAP + 1;
  }
}

function placeAtHome(rig: CameraRig, rooms: readonly Room[], room: Room, { width, height }: Size): Box {
  const { x, z, side } = labelAnchor(rooms, room, rig.viewDirection);
  const anchor = rig.projection.project(x, side === "above" ? WALL_HEIGHT : 0, z);
  return {
    x: clamp(anchor.x - width / 2, SCREEN_EDGE, rig.projection.width - width - SCREEN_EDGE),
    y: clamp(anchor.y + OFFSET_BY_SIDE[side](height), HIGHEST_AT_HOME, rig.freeHeight - height - 2),
    width,
    height,
  };
}

export function labelBoxesAtHome(
  rig: CameraRig,
  rooms: readonly Room[],
  sizeOf: (room: Room) => Size,
  obstacle: Box | null,
) {
  const taken = obstacle ? [obstacle] : [];
  return new Map(
    rooms.map((room): [Room, Box] => {
      const box = placeAtHome(rig, rooms, room, sizeOf(room));
      moveBelowOthers(box, taken);
      taken.push(box);
      return [room, box];
    }),
  );
}

export function labelBoxInMiddle({ projection, freeHeight }: CameraRig, room: Room, size: Size): Box {
  const { width, height } = size;
  const { x, y } = projection.project(room.x + room.width / 2, 0, room.z + room.depth / 2);
  return {
    x: clamp(x - width / 2, SCREEN_EDGE, projection.width - width - SCREEN_EDGE),
    y: clamp(y - height / 2, HIGHEST_IN_ROOM, freeHeight - height - ROOM_FOR_PHASE_RING),
    width,
    height,
  };
}

export const hasRoomForBin = (rig: CameraRig, { x, width }: Box) =>
  x + width + ROOM_FOR_BIN <= rig.projection.width;
