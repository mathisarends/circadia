import { clamp } from "./numbers";

export const DAY_MINUTES = 1440;
export const SUN = { rise: 465, set: 960 };
export type SunEvent = keyof typeof SUN;

const STRIP_STARTS_AT = 240;
const SIMULATED_START = 1270;
const startedAt = performance.now();

export const wrapMinutes = (minutes: number) => ((minutes % DAY_MINUTES) + DAY_MINUTES) % DAY_MINUTES;
export const minutesIntoStrip = (time: number) => wrapMinutes(time - STRIP_STARTS_AT);
export const timeInStrip = (minutes: number) => wrapMinutes(STRIP_STARTS_AT + minutes);
export const clockNow = () => SIMULATED_START + (performance.now() - startedAt) / 60000;

export const daylightAt = (time: number) => clamp(Math.min((time - 440) / 110, (990 - time) / 110), 0, 1);

export function clockText(time: number) {
  const minutes = Math.floor(wrapMinutes(time));
  const twoDigits = (number: number) => String(number).padStart(2, "0");
  return `${twoDigits(Math.floor(minutes / 60))}:${twoDigits(minutes % 60)}`;
}
