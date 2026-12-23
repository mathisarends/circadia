export type Rgb = [red: number, green: number, blue: number];
type ColorStop = readonly [position: number, red: number, green: number, blue: number];

export const LAMP_COLORS: readonly ColorStop[] = [
  [0, 218, 231, 255],
  [20, 255, 246, 233],
  [45, 255, 226, 182],
  [63, 255, 205, 138],
  [87, 255, 170, 84],
  [100, 255, 146, 58],
];

export const SKY_TOP_COLORS: readonly ColorStop[] = [
  [0, 9, 13, 32],
  [390, 16, 22, 52],
  [465, 66, 78, 128],
  [540, 104, 152, 206],
  [720, 92, 148, 212],
  [900, 112, 154, 204],
  [960, 92, 88, 142],
  [1030, 30, 34, 76],
  [1110, 9, 13, 32],
];

export const SKY_LOW_COLORS: readonly ColorStop[] = [
  [0, 18, 24, 52],
  [390, 38, 40, 82],
  [465, 240, 156, 104],
  [540, 206, 220, 232],
  [720, 188, 214, 238],
  [900, 236, 212, 180],
  [960, 242, 132, 82],
  [1030, 92, 60, 104],
  [1110, 18, 24, 52],
];

const colorOf = ([, red, green, blue]: ColorStop): Rgb => [red, green, blue];

export const mixColors = (from: Rgb, to: Rgb, share: number) =>
  from.map((channel, index) => channel + (to[index] - channel) * share) as Rgb;

export function colorAt(stops: readonly ColorStop[], position: number): Rgb {
  const next = stops.findIndex(([start]) => start >= position);
  if (next === 0) return colorOf(stops[0]);
  if (next < 0) return colorOf(stops[stops.length - 1]);
  const before = stops[next - 1];
  const after = stops[next];
  return mixColors(colorOf(before), colorOf(after), (position - before[0]) / (after[0] - before[0]));
}

export const rgba = (color: Rgb, alpha = 1) => `rgba(${color.map(Math.round).join(",")},${alpha})`;

export const lampColor = (warmth: number) => rgba(colorAt(LAMP_COLORS, warmth));
export const paleLampColor = (warmth: number) =>
  rgba(mixColors(colorAt(LAMP_COLORS, warmth), [255, 255, 255], 0.6));
