import {
  CanvasTexture,
  Color,
  MeshBasicMaterial,
  MeshStandardMaterial,
  RepeatWrapping,
  SRGBColorSpace,
  type Material,
  type MeshBasicMaterialParameters,
  type Object3D,
  type Texture,
} from "three";
import { colorAt, LAMP_COLORS } from "../core/colors";
import type { RoomType } from "../home/types";

export const WHITE = new Color(1, 1, 1);

export interface RugColors {
  border: string;
  field: string;
  stripe: string;
}

export interface RoomDesign {
  wall: string;
  floor: Texture;
  rug: RugColors;
}

export interface Look {
  glow: Texture;
  pulse: Texture;
  dots: Texture;
  cutWallTop: Material;
  cutWallSide: Material;
  rooms: Record<RoomType, RoomDesign>;
}

export const lampThreeColor = (warmth: number) => {
  const [red, green, blue] = colorAt(LAMP_COLORS, warmth);
  return new Color().setRGB(red / 255, green / 255, blue / 255, SRGBColorSpace);
};

export const matte = (color: string, roughness = 0.88) => new MeshStandardMaterial({ color, roughness });

export const flat = (options: MeshBasicMaterialParameters) =>
  new MeshBasicMaterial({ toneMapped: false, ...options });

function paintTexture(size: number, paint: (context: CanvasRenderingContext2D, size: number) => void) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  paint(canvas.getContext("2d")!, size);
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.wrapS = texture.wrapT = RepeatWrapping;
  texture.anisotropy = 8;
  return texture;
}

const plankTexture = (colors: string[], seamColor: string) =>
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

const glowTexture = () =>
  paintTexture(128, (context, size) => {
    const middle = size / 2;
    const gradient = context.createRadialGradient(middle, middle, 0, middle, middle, middle);
    gradient.addColorStop(0, "rgba(255,255,255,1)");
    gradient.addColorStop(0.18, "rgba(255,255,255,.5)");
    gradient.addColorStop(0.5, "rgba(255,255,255,.12)");
    gradient.addColorStop(1, "rgba(255,255,255,0)");
    context.fillStyle = gradient;
    context.fillRect(0, 0, size, size);
  });

const pulseTexture = () =>
  paintTexture(128, (context, size) => {
    context.strokeStyle = "#fff";
    context.lineWidth = 7;
    context.beginPath();
    context.arc(size / 2, size / 2, size / 2 - 8, 0, 2 * Math.PI);
    context.stroke();
  });

const dotTexture = () =>
  paintTexture(64, (context, size) => {
    context.fillStyle = "#fff";
    context.beginPath();
    context.arc(size / 2, size / 2, 3.2, 0, 2 * Math.PI);
    context.fill();
  });

export const createLook = (): Look => ({
  glow: glowTexture(),
  pulse: pulseTexture(),
  dots: dotTexture(),
  cutWallTop: flat({ color: "#565a6b" }),
  cutWallSide: flat({ color: "#262a3a" }),
  rooms: {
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
  },
});

export function disposeObject(object: Object3D) {
  object.traverse((part) => {
    const { geometry, material } = part as Partial<{
      geometry: { dispose(): void };
      material: Material | Material[];
    }>;
    geometry?.dispose();
    for (const each of [material ?? []].flat()) each.dispose();
  });
}
