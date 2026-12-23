import { DAY_MINUTES, minutesIntoStrip, timeInStrip } from "../core/clock";
import { clamp } from "../core/numbers";

export const STRIP_SIDE = 24;
export const CURVE_TOP = 20;
export const CURVE_BOTTOM = 42;
const NARROW_BELOW = 620;

export class StripScale {
  constructor(
    readonly width: number,
    readonly height: number,
  ) {}

  get isNarrow() {
    return this.width < NARROW_BELOW;
  }

  get curveHeight() {
    return this.height - CURVE_BOTTOM - CURVE_TOP;
  }

  xOfMinutes(minutes: number) {
    return STRIP_SIDE + (minutes / DAY_MINUTES) * (this.width - 2 * STRIP_SIDE);
  }

  xOfTime(time: number) {
    return this.xOfMinutes(minutesIntoStrip(time));
  }

  minutesOfWidth(width: number) {
    return (width / (this.width - 2 * STRIP_SIDE)) * DAY_MINUTES;
  }

  timeAtX(x: number) {
    return timeInStrip(clamp(this.minutesOfWidth(x - STRIP_SIDE), 0, DAY_MINUTES - 1));
  }

  yOfBrightness(brightness: number) {
    return this.height - CURVE_BOTTOM - (brightness / 100) * this.curveHeight;
  }
}
