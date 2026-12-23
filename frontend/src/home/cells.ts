import { roundToMillimeter, sum } from "../core/numbers";
import type { Outline, Point, Rectangle } from "./types";

export const TINY = 1e-6;

export interface Cells {
  xs: number[];
  zs: number[];
  rows: boolean[][];
  has(column: number, row: number): boolean;
}

export type CellPosition = [column: number, row: number];

export const sortedStops = (values: readonly number[]) =>
  [...new Set(values.map(roundToMillimeter))].sort((a, b) => a - b);

export function cellsBetween(xs: number[], zs: number[], isInside: (x: number, z: number) => boolean): Cells {
  const rows = zs
    .slice(1)
    .map((z, row) => xs.slice(1).map((x, column) => isInside((xs[column] + x) / 2, (zs[row] + z) / 2)));
  return { xs, zs, rows, has: (column, row) => Boolean(rows[row]?.[column]) };
}

export const cellArea = ({ xs, zs }: Cells, column: number, row: number) =>
  (xs[column + 1] - xs[column]) * (zs[row + 1] - zs[row]);

export const filledArea = (cells: Cells) =>
  sum(
    cells.rows.flatMap((row, rowIndex) =>
      row.map((filled, column) => (filled ? cellArea(cells, column, rowIndex) : 0)),
    ),
  );

export function largestRectangles({ xs, zs, has }: Cells): Rectangle[] {
  const isFilled = (left: number, right: number, top: number, bottom: number) => {
    for (let column = left; column < right; column++)
      for (let row = top; row < bottom; row++) if (!has(column, row)) return false;
    return true;
  };
  const canGrow = (left: number, right: number, top: number, bottom: number) =>
    isFilled(left - 1, left, top, bottom) ||
    isFilled(right, right + 1, top, bottom) ||
    isFilled(left, right, top - 1, top) ||
    isFilled(left, right, bottom, bottom + 1);

  const found: Rectangle[] = [];
  for (let left = 0; left < xs.length - 1; left++)
    for (let top = 0; top < zs.length - 1; top++)
      for (let right = left + 1; right < xs.length; right++)
        for (let bottom = top + 1; bottom < zs.length; bottom++)
          if (isFilled(left, right, top, bottom) && !canGrow(left, right, top, bottom))
            found.push({
              x: xs[left],
              z: zs[top],
              width: xs[right] - xs[left],
              depth: zs[bottom] - zs[top],
            });
  return found.sort((a, b) => b.width * b.depth - a.width * a.depth);
}

export function connectedParts(cells: Cells): CellPosition[][] {
  const visited = new Set<string>();
  const parts: CellPosition[][] = [];
  cells.rows.forEach((row, rowIndex) =>
    row.forEach((filled, columnIndex) => {
      if (!filled || visited.has(`${columnIndex},${rowIndex}`)) return;
      const part: CellPosition[] = [[columnIndex, rowIndex]];
      visited.add(`${columnIndex},${rowIndex}`);
      for (const [column, line] of part) {
        const neighbours: CellPosition[] = [
          [column + 1, line],
          [column - 1, line],
          [column, line + 1],
          [column, line - 1],
        ];
        for (const [nextColumn, nextLine] of neighbours) {
          const key = `${nextColumn},${nextLine}`;
          if (!cells.has(nextColumn, nextLine) || visited.has(key)) continue;
          visited.add(key);
          part.push([nextColumn, nextLine]);
        }
      }
      parts.push(part);
    }),
  );
  return parts;
}

function borderLinks({ xs, rows, has }: Cells) {
  const cornerAt = (column: number, row: number) => row * xs.length + column;
  const links: [from: number, to: number][] = [];
  rows.forEach((row, rowIndex) =>
    row.forEach((filled, column) => {
      if (!filled) return;
      const topLeft = cornerAt(column, rowIndex);
      const topRight = cornerAt(column + 1, rowIndex);
      const bottomRight = cornerAt(column + 1, rowIndex + 1);
      const bottomLeft = cornerAt(column, rowIndex + 1);
      if (!has(column, rowIndex - 1)) links.push([topLeft, topRight]);
      if (!has(column + 1, rowIndex)) links.push([topRight, bottomRight]);
      if (!has(column, rowIndex + 1)) links.push([bottomRight, bottomLeft]);
      if (!has(column - 1, rowIndex)) links.push([bottomLeft, topLeft]);
    }),
  );
  return links;
}

const isBend = ([ax, az]: Point, [x, z]: Point, [bx, bz]: Point) =>
  Math.abs((x - ax) * (bz - z) - (z - az) * (bx - x)) > TINY;

export function outlineAround(cells: Cells): Outline | null {
  const links = borderLinks(cells);
  const nextCorner = new Map(links);
  const touchesItself = nextCorner.size < links.length;
  if (!links.length || touchesItself) return null;

  const [[first]] = links;
  const loop: Outline = [];
  let corner = first;
  do {
    loop.push([cells.xs[corner % cells.xs.length], cells.zs[Math.floor(corner / cells.xs.length)]]);
    corner = nextCorner.get(corner)!;
  } while (corner !== first);

  const hasHole = loop.length !== links.length;
  if (hasHole) return null;
  return loop.filter((point, index) => isBend(loop.at(index - 1)!, point, loop[(index + 1) % loop.length]));
}
