import { roundToTenCentimeters } from "../core/numbers";

export const WALL_SNAP = 0.35;

export interface SnapStop {
  at: number;
  reach: number;
}

export function snapToStops(value: number, stops: readonly SnapStop[]) {
  let snapped = roundToTenCentimeters(value);
  let closest = Infinity;
  for (const { at, reach } of stops) {
    const distance = Math.abs(at - value);
    if (distance < Math.min(closest, reach)) {
      closest = distance;
      snapped = at;
    }
  }
  return snapped;
}
