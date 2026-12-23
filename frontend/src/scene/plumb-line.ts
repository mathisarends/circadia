import { CylinderGeometry, DoubleSide, Group, Mesh, RingGeometry, type Scene } from "three";
import { LAMP_HEIGHTS } from "../home/measures";
import type { Lamp } from "../home/types";
import { flat } from "./look";

export class PlumbLine {
  private readonly group = new Group();

  constructor(overlay: Scene) {
    const line = new Mesh(
      new CylinderGeometry(0.006, 0.006, LAMP_HEIGHTS.ceiling, 6),
      flat({ color: "#fff", transparent: true, opacity: 0.55 }),
    );
    line.position.y = LAMP_HEIGHTS.ceiling / 2;
    const ring = new Mesh(
      new RingGeometry(0.1, 0.125, 40),
      flat({ color: "#fff", transparent: true, opacity: 0.9, side: DoubleSide }),
    );
    ring.rotation.x = -Math.PI / 2;
    ring.position.y = 0.04;
    this.group.add(line, ring);
    overlay.add(this.group);
  }

  showBelow(lamp: Lamp | null) {
    this.group.visible = lamp !== null;
    if (lamp) this.group.position.set(lamp.x, 0, lamp.z);
  }
}
