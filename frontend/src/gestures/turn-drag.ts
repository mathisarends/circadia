import type { CameraRig } from "../scene/camera-rig";
import type { Studio } from "../studio/studio";
import type { Drag, ScreenPoint } from "./drag";

const TURN_PER_PIXEL = 0.005;

export class TurnDrag implements Drag {
  readonly kind = "turn";
  private readonly turnBefore: number;

  constructor(
    private readonly studio: Studio,
    private readonly rig: CameraRig,
    private readonly start: ScreenPoint,
  ) {
    this.turnBefore = rig.turnAngle;
  }

  move(point: ScreenPoint) {
    this.rig.turn(this.turnBefore + (point.x - this.start.x) * TURN_PER_PIXEL);
  }

  end() {
    this.studio.drag = null;
    this.studio.changed();
  }
}
