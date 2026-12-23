import type { StripScale } from "./strip-scale";

const LAYERS = [
  { width: 30, alpha: 0.1 },
  { width: 22, alpha: 0.16 },
  { width: 14, alpha: 0.3 },
  { width: 7, alpha: 0.5 },
];
const SOFTENING_SCALES = [1 / 3, 1 / 6, 1 / 3];

export class Glow {
  private readonly steps = SOFTENING_SCALES.map((scale) => ({
    scale,
    canvas: document.createElement("canvas"),
  }));

  along(path: Path2D, color: CanvasGradient, { width, height }: StripScale) {
    let softened: HTMLCanvasElement | null = null;
    for (const { scale, canvas } of this.steps) {
      canvas.width = Math.ceil(width * scale);
      canvas.height = Math.ceil(height * scale);
      const context = canvas.getContext("2d")!;
      context.imageSmoothingQuality = "high";
      if (softened) context.drawImage(softened, 0, 0, canvas.width, canvas.height);
      else {
        context.scale(scale, scale);
        this.strokeLayers(context, path, color);
      }
      softened = canvas;
    }
    return softened!;
  }

  private strokeLayers(context: CanvasRenderingContext2D, path: Path2D, color: CanvasGradient) {
    context.lineCap = context.lineJoin = "round";
    context.strokeStyle = color;
    for (const { width, alpha } of LAYERS) {
      context.lineWidth = width;
      context.globalAlpha = alpha;
      context.stroke(path);
    }
  }
}
