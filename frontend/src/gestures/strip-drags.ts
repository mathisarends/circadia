import { minutesIntoStrip, wrapMinutes } from "../core/clock";
import type { StripScale } from "../day/strip-scale";
import type { Undo } from "../home/home";
import type { Phase } from "../home/types";
import type { Studio } from "../studio/studio";
import type { Drag, ScreenPoint } from "./drag";

interface CourseDragResult {
  undo: Undo;
  hasChanged: boolean;
  isCancelled: boolean;
}

export function finishCourseDrag(studio: Studio, { undo, hasChanged, isCancelled }: CourseDragResult) {
  const { home, view } = studio;
  studio.drag = null;
  if (hasChanged && isCancelled) undo();
  else if (hasChanged) {
    studio.addUndoStep(undo);
    home.forgetLightsOfRemovedPhases();
  }
  if (home.phaseIndexOf(view.phaseId) < 0) view.phaseId = null;
  studio.changed();
}

export class ScrubDrag implements Drag {
  readonly kind = "scrub";

  constructor(
    private readonly studio: Studio,
    private readonly timeAt: (point: ScreenPoint) => number,
  ) {}

  move(point: ScreenPoint) {
    this.studio.player.showTime(this.timeAt(point));
  }

  end() {
    this.studio.drag = null;
    this.studio.changed();
  }
}

export type TimingDirection = "start" | "fade" | "fade-upwards";

export class TimingDrag implements Drag {
  readonly kind = "timing";
  wantedStart: number;
  pushedAway: Phase | null = null;
  private readonly originalPhases: Phase[];
  private readonly phaseIndex: number;
  private readonly undo: Undo;

  constructor(
    private readonly studio: Studio,
    readonly phaseId: string,
    readonly direction: TimingDirection,
    private readonly scale: StripScale,
    private readonly start: ScreenPoint,
  ) {
    const { home } = studio;
    this.undo = home.remember();
    this.originalPhases = structuredClone(home.phases);
    this.phaseIndex = home.phaseIndexOf(phaseId);
    this.wantedStart = this.original.start;
  }

  get changesFade() {
    return this.direction !== "start";
  }

  private get original() {
    return this.originalPhases[this.phaseIndex];
  }

  move(point: ScreenPoint) {
    const { phaseEditor } = this.studio;
    const minutes = this.scale.minutesOfWidth(point.x - this.start.x);
    const { start, fade } = this.original;
    if (this.direction === "start") {
      this.wantedStart = wrapMinutes(start + minutes);
      this.pushedAway = phaseEditor.setStart(
        this.phaseIndex,
        this.originalPhases,
        minutesIntoStrip(start) + minutes,
      );
    } else
      phaseEditor.setFade(
        this.phaseIndex,
        fade + (this.direction === "fade" ? minutes : this.start.y - point.y),
      );
  }

  end(isCancelled: boolean) {
    finishCourseDrag(this.studio, { undo: this.undo, hasChanged: true, isCancelled });
  }
}
