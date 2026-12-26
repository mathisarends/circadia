import type { Undo } from "../home/home";
import type { Lamp, Light } from "../home/types";
import { lampLight } from "../light/course";
import type { LightByRoom, LightStep } from "../studio/light-editor";
import type { Studio } from "../studio/studio";
import type { Drag, ScreenPoint } from "./drag";
import { finishCourseDrag } from "./strip-drags";

const GRAB_DISTANCE = 16;
const SMALLEST_STEP = 0.5;

export type LightAxis = "brightness" | "warmth";

export interface LightTarget {
  lamp: Lamp | null;
  phaseId: string;
  isOnStrip: boolean;
}

export abstract class LightDrag implements Drag {
  readonly kind = "light";
  readonly lamp: Lamp | null;
  readonly phaseId: string;
  readonly isOnStrip: boolean;
  readonly was: Light;
  hasChanged = false;
  private readonly undo: Undo;
  private readonly before: LightByRoom;
  private readonly time: number;

  constructor(
    protected readonly studio: Studio,
    target: LightTarget,
    readonly axis: LightAxis,
  ) {
    const { home, lights, lightEditor } = studio;
    this.lamp = target.lamp;
    this.phaseId = target.phaseId;
    this.isOnStrip = target.isOnStrip;
    this.undo = home.remember();
    this.before = lightEditor.ofPhase(target.phaseId);
    this.time = lights.timeOfFullLight(home.phaseIndexOf(target.phaseId));
    this.was = target.lamp
      ? lampLight(home.roomOf(target.lamp)!.draft[target.phaseId], target.lamp)
      : lights.ofPhase(target.phaseId);
  }

  abstract move(point: ScreenPoint): void;

  end(isCancelled: boolean) {
    finishCourseDrag(this.studio, { undo: this.undo, hasChanged: this.hasChanged, isCancelled });
  }

  protected shift(step: LightStep) {
    this.hasChanged = true;
    this.studio.lightEditor.shift(this.lamp, this.phaseId, this.before, step);
    this.studio.player.showTime(this.time);
  }
}

export class PointDrag extends LightDrag {
  constructor(
    studio: Studio,
    target: LightTarget,
    private readonly start: ScreenPoint,
    private readonly curveHeight: number,
  ) {
    super(studio, target, "brightness");
  }

  move(point: ScreenPoint) {
    this.shift({ brightness: ((this.start.y - point.y) / this.curveHeight) * 100, warmth: 0 });
  }
}

export class RingDrag extends LightDrag {
  private readonly grabbedOffset: number;

  constructor(
    studio: Studio,
    target: LightTarget,
    axis: LightAxis,
    private readonly valueAt: (point: ScreenPoint) => number,
    start: ScreenPoint,
  ) {
    super(studio, target, axis);
    const offset = valueAt(start) - this.was[axis];
    this.grabbedOffset = Math.abs(offset) < GRAB_DISTANCE ? offset : 0;
  }

  move(point: ScreenPoint) {
    const goal = Math.min(100, Math.max(0, this.valueAt(point) - this.grabbedOffset));
    const step = goal - this.was[this.axis];
    if (!this.hasChanged && Math.abs(step) < SMALLEST_STEP) return;
    this.shift({ brightness: 0, warmth: 0, [this.axis]: step });
  }
}
