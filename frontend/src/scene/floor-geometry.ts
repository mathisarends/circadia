import { BufferGeometry, Float32BufferAttribute } from "three";
import { cellsBetween, sortedStops } from "../home/cells";
import { isInOutline } from "../home/outline";
import { outlineOf } from "../home/room-geometry";
import type { Floor } from "../home/types";

export function createFloorGeometry(room: Floor) {
  const outline = outlineOf(room);
  const xs = sortedStops(outline.map(([x]) => x));
  const zs = sortedStops(outline.map(([, z]) => z));
  const { rows } = cellsBetween(xs, zs, (x, z) => isInOutline(outline, x, z));
  const positions: number[] = [];
  const normals: number[] = [];
  const textureSpots: number[] = [];
  const addCorner = (x: number, z: number) => {
    positions.push(room.x + x, 0, room.z + z);
    normals.push(0, 1, 0);
    textureSpots.push(x / 2, (room.depth - z) / 2);
  };
  rows.forEach((row, rowIndex) =>
    row.forEach((isFilled, column) => {
      if (!isFilled) return;
      const [left, right] = [xs[column], xs[column + 1]];
      const [back, front] = [zs[rowIndex], zs[rowIndex + 1]];
      addCorner(left, back);
      addCorner(left, front);
      addCorner(right, back);
      addCorner(right, back);
      addCorner(left, front);
      addCorner(right, front);
    }),
  );
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
  geometry.setAttribute("normal", new Float32BufferAttribute(normals, 3));
  geometry.setAttribute("uv", new Float32BufferAttribute(textureSpots, 2));
  return geometry;
}
