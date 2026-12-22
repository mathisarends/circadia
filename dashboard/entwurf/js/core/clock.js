const DAY_MINUTES = 1440;
const STRIP_STARTS_AT = 240;
const SUN = { rise: 465, set: 960 };
const SIMULATED_START = 1270;

const startedAt = performance.now();

const wrapMinutes = (minutes) => ((minutes % DAY_MINUTES) + DAY_MINUTES) % DAY_MINUTES;
const minutesIntoStrip = (time) => wrapMinutes(time - STRIP_STARTS_AT);
const timeInStrip = (minutes) => wrapMinutes(STRIP_STARTS_AT + minutes);
const daylightAt = (time) => clamp(Math.min((time - 440) / 110, (990 - time) / 110), 0, 1);
const clockNow = () => SIMULATED_START + (performance.now() - startedAt) / 60000;

function clockText(time) {
  const minutes = Math.floor(wrapMinutes(time));
  const twoDigits = (number) => String(number).padStart(2, "0");
  return `${twoDigits(Math.floor(minutes / 60))}:${twoDigits(minutes % 60)}`;
}
