const TINY = 1e-6;
const roundToMillimeter = (value) => Math.round(value * 1000) / 1000;
const roundToCentimeter = (value) => Math.round(value * 100) / 100;
const roundToTenCentimeters = (value) => Math.round(value * 10) / 10;
const sortedStops = (values) => [...new Set(values.map(roundToMillimeter))].sort((a, b) => a - b);

function cellsBetween(xs, zs, isInside) {
  const rows = zs
    .slice(1)
    .map((z, row) => xs.slice(1).map((x, column) => isInside((xs[column] + x) / 2, (zs[row] + z) / 2)));
  return { xs, zs, rows, has: (column, row) => Boolean(rows[row]?.[column]) };
}

const cellArea = ({ xs, zs }, column, row) => (xs[column + 1] - xs[column]) * (zs[row + 1] - zs[row]);

const filledArea = (cells) =>
  sum(
    cells.rows.flatMap((row, rowIndex) =>
      row.map((filled, column) => (filled ? cellArea(cells, column, rowIndex) : 0)),
    ),
  );

function largestRectangles({ xs, zs, has }) {
  const isFilled = (left, right, top, bottom) => {
    for (let column = left; column < right; column++)
      for (let row = top; row < bottom; row++) if (!has(column, row)) return false;
    return true;
  };
  const canGrow = (left, right, top, bottom) =>
    isFilled(left - 1, left, top, bottom) ||
    isFilled(right, right + 1, top, bottom) ||
    isFilled(left, right, top - 1, top) ||
    isFilled(left, right, bottom, bottom + 1);

  const found = [];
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

function connectedParts(cells) {
  const visited = new Set();
  const parts = [];
  cells.rows.forEach((row, rowIndex) =>
    row.forEach((filled, columnIndex) => {
      if (!filled || visited.has(`${columnIndex},${rowIndex}`)) return;
      const part = [];
      const waiting = [[columnIndex, rowIndex]];
      visited.add(`${columnIndex},${rowIndex}`);
      while (waiting.length) {
        const [column, line] = waiting.pop();
        part.push([column, line]);
        for (const [nextColumn, nextLine] of [
          [column + 1, line],
          [column - 1, line],
          [column, line + 1],
          [column, line - 1],
        ]) {
          const key = `${nextColumn},${nextLine}`;
          if (!cells.has(nextColumn, nextLine) || visited.has(key)) continue;
          visited.add(key);
          waiting.push([nextColumn, nextLine]);
        }
      }
      parts.push(part);
    }),
  );
  return parts;
}

function borderLinks({ xs, rows, has }) {
  const cornerAt = (column, row) => row * xs.length + column;
  const links = [];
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

const isBend = ([ax, az], [x, z], [bx, bz]) => Math.abs((x - ax) * (bz - z) - (z - az) * (bx - x)) > TINY;

function outlineAround(cells) {
  const links = borderLinks(cells);
  const nextCorner = new Map(links);
  const touchesItself = nextCorner.size < links.length;
  if (!links.length || touchesItself) return null;

  const [[first]] = links;
  const loop = [];
  let corner = first;
  do {
    loop.push([cells.xs[corner % cells.xs.length], cells.zs[Math.floor(corner / cells.xs.length)]]);
    corner = nextCorner.get(corner);
  } while (corner !== first);

  const hasHole = loop.length !== links.length;
  if (hasHole) return null;
  return loop.filter((point, index) => isBend(loop.at(index - 1), point, loop[(index + 1) % loop.length]));
}

function areaOf(outline) {
  const doubled = outline.map(([x, z], index) => {
    const [nextX, nextZ] = outline[(index + 1) % outline.length];
    return x * nextZ - nextX * z;
  });
  return Math.abs(sum(doubled)) / 2;
}

function isInOutline(outline, x, z) {
  let inside = false;
  outline.forEach(([ax, az], index) => {
    const [bx, bz] = outline[(index + 1) % outline.length];
    if (az > z !== bz > z && x < ax + ((z - az) * (bx - ax)) / (bz - az)) inside = !inside;
  });
  return inside;
}

const isInRectangle = (rectangle, x, z) =>
  x > rectangle.x &&
  x < rectangle.x + rectangle.width &&
  z > rectangle.z &&
  z < rectangle.z + rectangle.depth;

const rectangleBetween = ([ax, az], [bx, bz]) => ({
  x: Math.min(ax, bx),
  z: Math.min(az, bz),
  width: Math.abs(bx - ax),
  depth: Math.abs(bz - az),
});
