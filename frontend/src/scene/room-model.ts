import {
  BufferGeometry,
  Group,
  HemisphereLight,
  Mesh,
  MeshStandardMaterial,
  Scene,
  type MeshBasicMaterial,
  type Texture,
} from "three";
import { hallOf } from "../home/doors";
import { doorsOf } from "../home/doors";
import { floorOf } from "../home/room-geometry";
import type { FloorPlan, Light, Room } from "../home/types";
import { createFloorGeometry } from "./floor-geometry";
import { disposeObject, flat, matte, type Look } from "./look";
import { createFloorCovering } from "./rug";
import { plannedWallsOf, Walls } from "./walls";

export class RoomModel {
  readonly scene = new Scene();
  readonly contents = new Group();
  readonly daylight = new HemisphereLight("#dfe8ff", "#8a7a68", 0);
  readonly walls: Walls;
  readonly grid: Mesh<BufferGeometry, MeshBasicMaterial>;
  glow: Light = { brightness: 0, warmth: 70 };
  sunken = 1;
  private readonly floor: Mesh<BufferGeometry, MeshStandardMaterial>;
  private readonly textures: Texture[];
  private covering = new Group();
  private signature = "";

  constructor(
    readonly room: Room,
    readonly risesAt: number,
    private readonly look: Look,
  ) {
    const design = look.rooms[room.type];
    const floorTexture = design.floor.clone();
    const gridTexture = look.dots.clone();
    gridTexture.repeat.set(8, 8);
    this.textures = [floorTexture, gridTexture];
    this.walls = new Walls(this.scene, matte(design.wall, 0.95), look);
    this.floor = this.addFloor(new MeshStandardMaterial({ roughness: 0.75, map: floorTexture }), 0);
    this.floor.receiveShadow = true;
    this.grid = this.addFloor(
      flat({ map: gridTexture, transparent: true, opacity: 0, depthWrite: false }),
      0.03,
    );
    this.grid.visible = false;
    this.contents.add(this.covering);
    this.scene.add(this.contents, this.daylight);
  }

  shape(plan: FloorPlan) {
    const { room } = this;
    const walls = plannedWallsOf(plan, room);
    const signature = JSON.stringify([
      floorOf(room),
      doorsOf(plan, room),
      walls.map(({ isShared }) => isShared),
      room === hallOf(plan),
    ]);
    if (this.signature === signature) return false;
    this.signature = signature;

    this.floor.geometry.dispose();
    this.floor.geometry = this.grid.geometry = createFloorGeometry(room);
    this.walls.rebuild(plan, room, walls);
    this.contents.remove(this.covering);
    disposeObject(this.covering);
    this.covering = createFloorCovering(plan, room, this.look.rooms[room.type].rug);
    this.contents.add(this.covering);
    return true;
  }

  dispose() {
    this.walls.clear();
    disposeObject(this.floor);
    disposeObject(this.grid);
    disposeObject(this.covering);
    for (const texture of this.textures) texture.dispose();
    this.daylight.dispose();
  }

  private addFloor<M extends MeshBasicMaterial | MeshStandardMaterial>(material: M, height: number) {
    const mesh = new Mesh(new BufferGeometry(), material);
    mesh.position.y = height;
    mesh.frustumCulled = false;
    this.scene.add(mesh);
    return mesh;
  }
}
