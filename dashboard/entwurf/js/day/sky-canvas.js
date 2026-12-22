const SKY_HEIGHT = 26;
const skyCanvas = byId("sky");

function drawStars(context) {
  for (let index = 0; index < strip.width / 9; index++) {
    const x = (Math.sin(index * 91.7) * 0.5 + 0.5) * strip.width;
    const sparkle = Math.sin(index * 37.3) * 0.5 + 0.5;
    const time = timeAtX(x);
    if (time > 420 && time < 1060) continue;
    context.fillStyle = `rgba(255,250,235,${0.3 + 0.5 * sparkle})`;
    context.fillRect(x, 3 + ((index * 7.3) % 20), 1.2, 1.2);
  }
}

function drawSky() {
  const context = skyCanvas.getContext("2d");
  skyCanvas.width = strip.width * strip.pixelRatio;
  skyCanvas.height = SKY_HEIGHT * strip.pixelRatio;
  skyCanvas.style.height = `${SKY_HEIGHT}px`;
  context.scale(strip.pixelRatio, strip.pixelRatio);
  for (let x = 0; x < strip.width; x += 2) {
    const time = timeAtX(x);
    const gradient = context.createLinearGradient(0, 0, 0, SKY_HEIGHT);
    gradient.addColorStop(0, rgba(colorAt(SKY_TOP_COLORS, time)));
    gradient.addColorStop(1, rgba(colorAt(SKY_LOW_COLORS, time)));
    context.fillStyle = gradient;
    context.fillRect(x, 0, 2.5, SKY_HEIGHT);
  }
  drawStars(context);
}
