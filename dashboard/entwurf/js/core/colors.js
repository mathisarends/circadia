const LAMP_COLORS = [
  [0, 218, 231, 255],
  [20, 255, 246, 233],
  [45, 255, 226, 182],
  [63, 255, 205, 138],
  [87, 255, 170, 84],
  [100, 255, 146, 58],
];

const SKY_TOP_COLORS = [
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

const SKY_LOW_COLORS = [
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

function colorAt(stops, position) {
  const next = stops.findIndex(([start]) => start >= position);
  if (next <= 0) return stops.at(next).slice(1);
  const [startA, ...colorA] = stops[next - 1];
  const [startB, ...colorB] = stops[next];
  const share = (position - startA) / (startB - startA);
  return colorA.map((channel, index) => channel + (colorB[index] - channel) * share);
}

const rgba = (color, alpha = 1) => `rgba(${color.map(Math.round).join(",")},${alpha})`;
const lampColor = (warmth) => rgba(colorAt(LAMP_COLORS, warmth));
const paleLampColor = (warmth) =>
  rgba(colorAt(LAMP_COLORS, warmth).map((channel) => channel + (255 - channel) * 0.6));

const WARMTH_WORDS = [
  [12, "kühl"],
  [35, "neutral"],
  [55, "warmweiß"],
  [76, "warm"],
];
const warmthWord = (warmth) => WARMTH_WORDS.find(([limit]) => warmth < limit)?.[1] ?? "sehr warm";
const lightText = ({ brightness, warmth }) => `${warmthWord(warmth)}, ${Math.round(brightness)} %`;
