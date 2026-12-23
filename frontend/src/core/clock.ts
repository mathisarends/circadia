import { clamp } from "./numbers";

export const DAY_MINUTES = 1440;
export type SunEvent = "rise" | "set";
export type SunTimes = Record<SunEvent, number>;

const STRIP_STARTS_AT = 240;
const SUN_IN_SKY_PICTURE: SunTimes = { rise: 465, set: 960 };

export const sun = { ...SUN_IN_SKY_PICTURE, isKnown: true };
const clock = { minute: 1270, setAt: performance.now() };

export const wrapMinutes = (minutes: number) => ((minutes % DAY_MINUTES) + DAY_MINUTES) % DAY_MINUTES;
export const minutesIntoStrip = (time: number) => wrapMinutes(time - STRIP_STARTS_AT);
export const timeInStrip = (minutes: number) => wrapMinutes(STRIP_STARTS_AT + minutes);
export const clockNow = () => wrapMinutes(clock.minute + (performance.now() - clock.setAt) / 60000);

export function setClock(minute: number) {
  Object.assign(clock, { minute, setAt: performance.now() });
}

export function setSun(times: SunTimes | null) {
  Object.assign(sun, times ?? SUN_IN_SKY_PICTURE, { isKnown: times !== null });
}

export function timeInSkyPicture(time: number) {
  const { rise, set } = SUN_IN_SKY_PICTURE;
  if (time < sun.rise) return (time / sun.rise) * rise;
  if (time < sun.set) return rise + ((time - sun.rise) / (sun.set - sun.rise)) * (set - rise);
  return set + ((time - sun.set) / (DAY_MINUTES - sun.set)) * (DAY_MINUTES - set);
}

export function daylightAt(time: number) {
  const pictured = timeInSkyPicture(time);
  return clamp(Math.min((pictured - 440) / 110, (990 - pictured) / 110), 0, 1);
}

export function clockText(time: number) {
  const minutes = Math.floor(wrapMinutes(time));
  const twoDigits = (number: number) => String(number).padStart(2, "0");
  return `${twoDigits(Math.floor(minutes / 60))}:${twoDigits(minutes % 60)}`;
}
