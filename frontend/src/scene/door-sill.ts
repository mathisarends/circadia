import { BoxGeometry, Mesh, type Scene } from "three";
import { WALL_THICKNESS } from "../home/measures";
import type { Door } from "../home/types";
import { disposeObject, flat } from "./look";

const HEIGHT = 0.024;

export class DoorSill {
  private readonly mesh = new Mesh(
    new BoxGeometry(1, HEIGHT, 1),
    flat({ color: "#d8c3a5", transparent: true }),
  );

  constructor(
    readonly door: Door,
    private readonly overlay: Scene,
  ) {
    this.mesh.position.y = HEIGHT / 2;
    overlay.add(this.mesh);
  }

  seat() {
    const { x, z, horizontal, width } = this.door;
    const depth = 2 * WALL_THICKNESS;
    this.mesh.position.x = x;
    this.mesh.position.z = z;
    this.mesh.scale.x = horizontal ? width : depth;
    this.mesh.scale.z = horizontal ? depth : width;
  }

  paint(isVisible: boolean, daylight: number) {
    this.mesh.visible = isVisible;
    this.mesh.material.opacity = 0.3 + 0.35 * daylight;
  }

  dispose() {
    this.overlay.remove(this.mesh);
    disposeObject(this.mesh);
  }
}
