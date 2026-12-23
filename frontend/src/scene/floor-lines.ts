import { BoxGeometry, CircleGeometry, Mesh, type BufferGeometry, type Scene } from "three";
import { placedOutlineOf, sharesLine, wallEnds, wallsOf, type WallSpan } from "../home/room-geometry";
import type { WallOrCorner } from "../home/reshaping";
import type { Room } from "../home/types";
import type { Highlight } from "../studio/view";
import { flat } from "./look";

const LINE_COLOR = "#ffcf8f";
const KNOB_COLOR = "#ffffff";

interface Line {
  span: WallSpan;
  thickness: number;
  opacity: number;
}

interface Knob {
  x: number;
  z: number;
  size: number;
}

interface Drawing {
  lines: Line[];
  knobs: Knob[];
}

function gripDrawing(room: Room, grip: WallOrCorner | undefined, knobSize: number): Drawing {
  const lines = wallsOf(room).map((span) => {
    const isHeld = grip && !grip.isCorner && grip.index === span.index;
    return { span, thickness: isHeld ? 0.07 : 0.025, opacity: isHeld ? 1 : 0.75 };
  });
  const knobs = placedOutlineOf(room).map(([x, z], index) => ({
    x,
    z,
    size: knobSize * (grip?.isCorner && grip.index === index ? 1.7 : 1),
  }));
  return { lines, knobs };
}

function alignmentDrawing(rooms: readonly Room[], room: Room): Drawing {
  const otherWalls = rooms.filter((other) => other !== room).flatMap(wallsOf);
  const lines = wallsOf(room).flatMap((wall) => {
    const aligned = otherWalls.filter((other) => sharesLine(other, wall));
    if (!aligned.length) return [];
    const from = Math.min(wall.from, ...aligned.map((other) => other.from));
    const to = Math.max(wall.to, ...aligned.map((other) => other.to));
    return [{ span: { ...wall, from, to }, thickness: 0.04, opacity: 1 }];
  });
  return { lines, knobs: [] };
}

function drawingOf(highlight: Highlight | null, rooms: readonly Room[], knobSize: number): Drawing {
  switch (highlight?.kind) {
    case "grips":
      return gripDrawing(highlight.room, highlight.grip, knobSize);
    case "alignment":
      return alignmentDrawing(rooms, highlight.room);
    case "door-spots":
      return {
        lines: highlight.spots.map((span) => ({ span, thickness: 0.05, opacity: 0.55 })),
        knobs: [],
      };
    case undefined:
      return { lines: [], knobs: [] };
  }
}

class MeshPool<G extends BufferGeometry> {
  private readonly meshes: ReturnType<MeshPool<G>["create"]>[] = [];

  constructor(
    private readonly overlay: Scene,
    private readonly geometry: G,
    private readonly color: string,
    private readonly renderOrder: number,
  ) {}

  take(count: number) {
    while (this.meshes.length < count) this.meshes.push(this.create());
    this.meshes.forEach((mesh, index) => {
      mesh.visible = index < count;
    });
    return this.meshes.slice(0, count);
  }

  private create() {
    const mesh = new Mesh(this.geometry, flat({ color: this.color, depthTest: false, transparent: true }));
    mesh.renderOrder = this.renderOrder;
    this.overlay.add(mesh);
    return mesh;
  }
}

export class FloorLines {
  private readonly lines: MeshPool<BoxGeometry>;
  private readonly knobs: MeshPool<CircleGeometry>;

  constructor(overlay: Scene) {
    this.lines = new MeshPool(overlay, new BoxGeometry(1, 1, 1), LINE_COLOR, 5);
    this.knobs = new MeshPool(overlay, new CircleGeometry(1, 28).rotateX(-Math.PI / 2), KNOB_COLOR, 6);
  }

  show(highlight: Highlight | null, rooms: readonly Room[], knobSize: number) {
    const { lines, knobs } = drawingOf(highlight, rooms, knobSize);
    this.lines.take(lines.length).forEach((mesh, index) => {
      const { span, thickness, opacity } = lines[index];
      const [[x0, z0], [x1, z1]] = wallEnds(span);
      mesh.material.opacity = opacity;
      mesh.position.set((x0 + x1) / 2, 0.02, (z0 + z1) / 2);
      mesh.scale.set(Math.max(thickness, Math.abs(x1 - x0)), 0.02, Math.max(thickness, Math.abs(z1 - z0)));
    });
    this.knobs.take(knobs.length).forEach((mesh, index) => {
      const { x, z, size } = knobs[index];
      mesh.position.set(x, 0.03, z);
      mesh.scale.setScalar(size);
    });
  }
}
