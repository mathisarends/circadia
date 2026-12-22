const WALL_HEIGHT = 1.7;
const CUT_WALL_HEIGHT = 0.16;
const WALL_THICKNESS = 0.07;
const CEILING_LAMP_HEIGHT = 1.95;

const WHITE = new THREE.Color(1, 1, 1);
const threeColor = ([red, green, blue]) =>
  new THREE.Color().setRGB(red / 255, green / 255, blue / 255, THREE.SRGBColorSpace);

const matte = (color, roughness = 0.88) => new THREE.MeshStandardMaterial({ color, roughness });
const flat = (options) => new THREE.MeshBasicMaterial({ toneMapped: false, ...options });

function paintTexture(size, paint) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  paint(canvas.getContext("2d"), size);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.anisotropy = 8;
  return texture;
}

const plankTexture = (colors, seamColor) =>
  paintTexture(512, (context, size) => {
    const rows = 8;
    const height = size / rows;
    const length = size * 0.62;
    for (let row = 0; row < rows; row++)
      for (let plank = -1; plank < 2; plank++) {
        const x = plank * length + ((row * 197) % size) * 0.6;
        context.fillStyle = colors[(row * 3 + plank + 4) % colors.length];
        context.fillRect(x, row * height, length, height);
        context.fillStyle = seamColor;
        context.fillRect(x, row * height, 2, height);
      }
    context.fillStyle = seamColor;
    for (let row = 0; row < rows; row++) context.fillRect(0, row * height, size, 2);
  });

const glowTexture = paintTexture(128, (context, size) => {
  const middle = size / 2;
  const gradient = context.createRadialGradient(middle, middle, 0, middle, middle, middle);
  gradient.addColorStop(0, "rgba(255,255,255,1)");
  gradient.addColorStop(0.18, "rgba(255,255,255,.5)");
  gradient.addColorStop(0.5, "rgba(255,255,255,.12)");
  gradient.addColorStop(1, "rgba(255,255,255,0)");
  context.fillStyle = gradient;
  context.fillRect(0, 0, size, size);
});

const pulseTexture = paintTexture(128, (context, size) => {
  context.strokeStyle = "#fff";
  context.lineWidth = 7;
  context.beginPath();
  context.arc(size / 2, size / 2, size / 2 - 8, 0, 7);
  context.stroke();
});

const dotTexture = paintTexture(64, (context, size) => {
  context.fillStyle = "#fff";
  context.beginPath();
  context.arc(size / 2, size / 2, 3.2, 0, 7);
  context.fill();
});

const cutWallTop = flat({ color: "#565a6b" });
const cutWallSide = flat({ color: "#262a3a" });

const ROOM_DESIGNS = {
  buero: {
    wall: "#e9e4da",
    floor: plankTexture(["#b98d5f", "#c1966a", "#af8354", "#c79e72"], "#8a6239"),
    rug: { border: "#4c6571", field: "#6d8993", stripe: "#5f7b86" },
  },
  flur: {
    wall: "#efe3cf",
    floor: plankTexture(["#9c6b45", "#a5734b", "#91623e", "#ab7a52"], "#6d452a"),
    rug: { border: "#823d31", field: "#a85a48", stripe: "#96493a" },
  },
  schlafen: {
    wall: "#cfd3cf",
    floor: plankTexture(["#c9ac88", "#d0b492", "#c2a47f", "#d6bb9a"], "#9d7f5b"),
    rug: { border: "#8f8a9e", field: "#b5afbd", stripe: "#a29cb0" },
  },
  wohnen: {
    wall: "#e4e2d2",
    floor: plankTexture(["#c4a076", "#cba981", "#bb966b", "#d1b18b"], "#957350"),
    rug: { border: "#5f6b4c", field: "#8a9670", stripe: "#7b8763" },
  },
};
const designOf = (room) => ROOM_DESIGNS[room.type] ?? ROOM_DESIGNS.wohnen;

function disposeAll(object) {
  object.traverse((part) => {
    part.geometry?.dispose();
    for (const material of [part.material ?? []].flat()) material.dispose();
  });
}
