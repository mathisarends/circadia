import { BoxGeometry, Mesh, type Material, type MeshStandardMaterial, type Scene } from "three";
import { TINY } from "../home/cells";
import { WALL_THICKNESS } from "../home/measures";
import { turnsInward } from "../home/outline";
import { hasNeighbourBehind, placedOutlineOf, pointOnWall, wallsOf, type Wall } from "../home/room-geometry";
import type { FloorPlan, Room } from "../home/types";
import { doorsInWall } from "../home/wall-sides";
import type { Look } from "./look";

const SHORTEST_PIECE = 0.02;
const LOWEST_WALL = 0.03;

const SIDE_FACES = {
  right: { nx: 1, nz: 0 },
  left: { nx: -1, nz: 0 },
  front: { nx: 0, nz: 1 },
  back: { nx: 0, nz: -1 },
};

export interface PlannedWall extends Wall {
  isShared: boolean;
}

export interface WallPiece {
  mesh: Mesh;
  wall: PlannedWall;
}

export const plannedWallsOf = ({ rooms }: FloorPlan, room: Room): PlannedWall[] =>
  wallsOf(room).map((wall) => ({ ...wall, isShared: hasNeighbourBehind(rooms, room, wall) }));

export class Walls {
  pieces: WallPiece[] = [];

  constructor(
    private readonly scene: Scene,
    private readonly inside: MeshStandardMaterial,
    private readonly look: Look,
  ) {}

  rebuild(plan: FloorPlan, room: Room, walls: PlannedWall[]) {
    const heights = new Map(this.pieces.map(({ mesh, wall }) => [`${wall.nx},${wall.nz}`, mesh.scale.y]));
    this.clear();
    for (const wall of walls)
      this.build(plan, room, wall, heights.get(`${wall.nx},${wall.nz}`) ?? LOWEST_WALL);
  }

  heightOf(wallIndex: number) {
    return this.pieces.find(({ wall }) => wall.index === wallIndex)?.mesh.scale.y ?? 0;
  }

  clear() {
    for (const { mesh } of this.pieces) {
      this.scene.remove(mesh);
      mesh.geometry.dispose();
    }
    this.pieces = [];
  }

  private build(plan: FloorPlan, room: Room, wall: PlannedWall, height: number) {
    const outline = placedOutlineOf(room);
    const corner = outline[wall.index];
    const next = outline[(wall.index + 1) % outline.length];
    const fillsInnerCorner = turnsInward(outline.at(wall.index - 1)!, corner, next);
    const overlap = fillsInnerCorner ? WALL_THICKNESS : 0;
    const startsAtCorner = Math.abs(corner[wall.horizontal ? 0 : 1] - wall.from) < TINY;
    const openings = doorsInWall(plan.doors, wall)
      .map(({ along, width }) => ({
        from: wall.from + along - width / 2,
        to: wall.from + along + width / 2,
      }))
      .sort((a, b) => a.from - b.from);

    let start = wall.from - (startsAtCorner ? overlap : 0);
    for (const opening of openings) {
      this.addPiece(wall, start, opening.from, height);
      start = opening.to;
    }
    this.addPiece(wall, start, wall.to + (startsAtCorner ? 0 : overlap), height);
  }

  private addPiece(wall: PlannedWall, from: number, to: number, height: number) {
    const length = to - from;
    if (length < SHORTEST_PIECE) return;
    const [width, depth] = wall.horizontal ? [length, WALL_THICKNESS] : [WALL_THICKNESS, length];
    const geometry = new BoxGeometry(width, 1, depth);
    geometry.translate(0, 0.5, 0);
    const mesh = new Mesh(geometry, this.materialsOf(wall));
    const [x, z] = pointOnWall(wall, (from + to) / 2);
    mesh.position.set(x + (wall.nx * WALL_THICKNESS) / 2, 0, z + (wall.nz * WALL_THICKNESS) / 2);
    mesh.scale.y = height;
    mesh.receiveShadow = true;
    this.scene.add(mesh);
    this.pieces.push({ mesh, wall });
  }

  private materialsOf(wall: Wall): Material[] {
    const { cutWallTop, cutWallSide } = this.look;
    const side = ({ nx, nz }: { nx: number; nz: number }) => {
      const looksInside = nx === wall.nx && nz === wall.nz;
      const looksAlong = wall.horizontal ? nz === 0 : nx === 0;
      return looksInside || looksAlong ? this.inside : cutWallSide;
    };
    const { right, left, front, back } = SIDE_FACES;
    return [side(right), side(left), cutWallTop, cutWallSide, side(front), side(back)];
  }
}
