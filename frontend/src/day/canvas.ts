export const canvasPixelRatio = () => Math.min(2, devicePixelRatio || 1);

export function fitCanvas(canvas: HTMLCanvasElement, width: number, height: number) {
  const pixelRatio = canvasPixelRatio();
  const pixelWidth = Math.round(width * pixelRatio);
  const pixelHeight = Math.round(height * pixelRatio);
  if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
  if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
  const context = canvas.getContext("2d")!;
  context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  context.clearRect(0, 0, width, height);
  return context;
}
