import { DAY_MINUTES, minutesIntoStrip } from "../core/clock";
import { clamp } from "../core/numbers";
import type { Phase } from "../home/types";
import { fadeOf } from "../light/course";
import type { StripScale } from "./strip-scale";

const POINT_WIDTH = 46;
const SPREADING_ROUNDS = 16;

export function spreadOut(positions: readonly number[], widths: readonly number[], stripWidth: number) {
  const spread = [...positions];
  for (let round = 0; round < SPREADING_ROUNDS; round++) {
    for (let index = 1; index < spread.length; index++) {
      const overlap = (widths[index - 1] + widths[index]) / 2 - spread[index] + spread[index - 1];
      if (overlap <= 0) continue;
      spread[index - 1] -= overlap / 2;
      spread[index] += overlap / 2;
    }
    spread.forEach((x, index) => {
      spread[index] = clamp(x, widths[index] / 2, stripWidth - widths[index] / 2);
    });
  }
  return spread;
}

export function phaseMiddles(phases: readonly Phase[], scale: StripScale) {
  const middles = phases.map((phase, index) => {
    const lightIsThere = minutesIntoStrip(phase.start) + fadeOf(phases, index);
    const next = phases[index + 1] as Phase | undefined;
    return scale.xOfMinutes((lightIsThere + (next ? minutesIntoStrip(next.start) : DAY_MINUTES)) / 2);
  });
  return spreadOut(
    middles,
    phases.map(() => POINT_WIDTH),
    scale.width,
  );
}
