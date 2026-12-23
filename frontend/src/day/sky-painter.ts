import { timeInSkyPicture } from "../core/clock";
import { colorAt, rgba, SKY_LOW_COLORS, SKY_TOP_COLORS } from "../core/colors";
import { fitCanvas } from "./canvas";
import type { StripScale } from "./strip-scale";

export const SKY_HEIGHT = 26;
const COLUMN = 2;
const STAR_EVERY = 9;
const STARS_FADE_AT = 420;
const STARS_RETURN_AT = 1060;

export function paintSky(canvas: HTMLCanvasElement, scale: StripScale) {
  const context = fitCanvas(canvas, scale.width, SKY_HEIGHT);
  for (let x = 0; x < scale.width; x += COLUMN) {
    const time = timeInSkyPicture(scale.timeAtX(x));
    const gradient = context.createLinearGradient(0, 0, 0, SKY_HEIGHT);
    gradient.addColorStop(0, rgba(colorAt(SKY_TOP_COLORS, time)));
    gradient.addColorStop(1, rgba(colorAt(SKY_LOW_COLORS, time)));
    context.fillStyle = gradient;
    context.fillRect(x, 0, COLUMN + 0.5, SKY_HEIGHT);
  }
  paintStars(context, scale);
}

function paintStars(context: CanvasRenderingContext2D, scale: StripScale) {
  const scattered = (seed: number) => Math.sin(seed) * 0.5 + 0.5;
  for (let index = 0; index < scale.width / STAR_EVERY; index++) {
    const x = scattered(index * 91.7) * scale.width;
    const time = timeInSkyPicture(scale.timeAtX(x));
    if (time > STARS_FADE_AT && time < STARS_RETURN_AT) continue;
    context.fillStyle = `rgba(255,250,235,${0.3 + 0.5 * scattered(index * 37.3)})`;
    context.fillRect(x, 3 + ((index * 7.3) % 20), 1.2, 1.2);
  }
}
