const track = byId("track");
const strip = { width: 0, height: 124, pixelRatio: 1 };
const STRIP_SIDE = 24;
const CURVE_BOTTOM = 42;
const CURVE_TOP = 20;

const curveHeight = () => strip.height - CURVE_BOTTOM - CURVE_TOP;
const xOfMinutes = (minutes) => STRIP_SIDE + (minutes / DAY_MINUTES) * (strip.width - 2 * STRIP_SIDE);
const xOfTime = (time) => xOfMinutes(minutesIntoStrip(time));
const minutesOfWidth = (width) => (width / (strip.width - 2 * STRIP_SIDE)) * DAY_MINUTES;
const timeAtX = (x) => timeInStrip(clamp(minutesOfWidth(x - STRIP_SIDE), 0, DAY_MINUTES - 1));
const yOfBrightness = (brightness) => strip.height - CURVE_BOTTOM - (brightness / 100) * curveHeight();
const isNarrow = () => strip.width < 620;
