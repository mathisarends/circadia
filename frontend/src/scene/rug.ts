import { BoxGeometry, Group, Mesh } from "three";
import { entranceOf, hallOf, wayInside } from "../home/doors";
import { isInPart, mainRectangleOf, middleOf } from "../home/room-geometry";
import type { Door, FloorPlan, Point, Rectangle, Room } from "../home/types";
import { matte, type RugColors } from "./look";

const DOORMAT_COLOR = "#4b4f5e";
const RUG_MOVES_FROM_DOOR = 0.25;

function createSlab(width: number, depth: number, height: number, color: string) {
  const slab = new Mesh(new BoxGeometry(width, 0.02, depth), matte(color, 0.97));
  slab.position.y = height;
  slab.receiveShadow = true;
  return slab;
}

function createRug({ border, field, stripe }: RugColors, area: Rectangle) {
  const isWide = area.width >= area.depth;
  const width = area.width * (isWide ? 0.65 : 0.58);
  const depth = area.depth * (isWide ? 0.56 : 0.6);
  const length = isWide ? width : depth;
  const rug = new Group();
  rug.add(createSlab(width, depth, 0.005, border));
  rug.add(createSlab(width - 0.16, depth - 0.16, 0.01, field));
  for (let position = -length / 2 + 0.24; position < length / 2 - 0.16; position += 0.3) {
    const slab = isWide
      ? createSlab(0.07, depth - 0.16, 0.0125, stripe)
      : createSlab(width - 0.16, 0.07, 0.0125, stripe);
    slab.position[isWide ? "x" : "z"] = position;
    rug.add(slab);
  }
  return rug;
}

function createDoormat(door: Door, [dx, dz]: Point) {
  const [width, depth] = door.horizontal ? [0.74, 0.5] : [0.5, 0.74];
  const mat = createSlab(width, depth, 0.0065, DOORMAT_COLOR);
  mat.position.x = door.x + dx * 0.42;
  mat.position.z = door.z + dz * 0.42;
  return mat;
}

export function createFloorCovering(plan: FloorPlan, room: Room, colors: RugColors) {
  const area = mainRectangleOf(room);
  const [x, z] = middleOf(area);
  const rug = createRug(colors, area);
  rug.position.set(x, 0, z);
  const covering = new Group();
  covering.add(rug);

  const entrance = entranceOf(plan);
  if (!entrance || room !== hallOf(plan)) return covering;
  const inside = wayInside(plan.rooms, entrance);
  if (isInPart(area, entrance.x, entrance.z)) {
    rug.position.x += inside[0] * RUG_MOVES_FROM_DOOR;
    rug.position.z += inside[1] * RUG_MOVES_FROM_DOOR;
  }
  covering.add(createDoormat(entrance, inside));
  return covering;
}
