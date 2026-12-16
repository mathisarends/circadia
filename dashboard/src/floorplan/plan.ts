// A floor plan that Circadia suggests from the rooms it knows and that people then adjust.
// Plan coordinates are metres: x grows to the right, y grows downwards.
// Rooms are polygons whose walls run along the two axes, so an L-shaped hallway works.

export type Detects = "motion" | "presence";
export type Fixture = "ceiling" | "floor" | "table";

export type RecognizedRoom = {
  id: string;
  name: string;
  lamps: string[];
  sensors: { id: string; detects: Detects }[];
};

export type Point = { x: number; y: number };
export type Rect = { x: number; y: number; w: number; h: number };

export type Device = {
  id: string;
  kind: "lamp" | "sensor";
  detects?: Detects;
  fixture?: Fixture;
  x: number;
  y: number;
  /** Height above the floor in metres. */
  z: number;
  /** Degrees clockwise from the top of the plan. */
  facing: number;
};

export type PlanRoom = {
  id: string;
  name: string;
  corridor: boolean;
  /** Added by hand, without lamps or sensors. */
  extra: boolean;
  outline: Point[];
  devices: Device[];
};

export type Door = Point & {
  /** The second room is null for the front door. */
  rooms: [string, string | null];
  /** True when the door sits in a wall that runs from top to bottom. */
  vertical: boolean;
  width: number;
};

export type Wall = { x1: number; y1: number; x2: number; y2: number };

export type Hint = { tone: "ok" | "info" | "warn"; text: string };

export type Analysis = {
  /** Share of the floor that the room's sensors see, or null without sensors. */
  share: number | null;
  hints: Hint[];
  /** Where a first sensor would see the most, for rooms without one. */
  ghost: { sensor: Device; share: number } | null;
};

export const WALL_HEIGHT = 2.5;

// Placeholder values until Circadia reads them from the device model.
export const FIELD: Record<Detects, { angle: number; range: number }> = {
  motion: { angle: 100, range: 5 },
  presence: { angle: 100, range: 6 },
};

export const FIXTURE_HEIGHT: Record<Fixture, number> = { ceiling: 2.4, floor: 1.5, table: 0.8 };

const DEPTH = 3.6;
const HALL = 1.4;
const ENTRY = 1.4;
const NEAR = 0.06;
const SNAP = 0.3;
const MIN_EDGE = 0.3;
const INSET = 0.15;
const EPS = 1e-9;

const AREAS: [RegExp, number][] = [
  [/wohn|living/i, 22],
  [/schlaf|bed/i, 14],
  [/kind/i, 12],
  [/arbeit|büro|office|study/i, 11],
  [/küche|kitchen/i, 9],
  [/ess/i, 10],
  [/bad|wc|dusch|bath/i, 6],
  [/balkon/i, 5],
  [/abstell|vorrat|hwr/i, 3],
];

export const round1 = (value: number) => Math.round(value * 10) / 10 + 0;

export const isCorridor = (name: string) => /flur|diele|gang|korridor|hall/i.test(name);

export const typicalArea = (name: string) => AREAS.find(([pattern]) => pattern.test(name))?.[1] ?? 12;

/** Turns `nachttisch_links` into `Nachttisch Links`. */
export function label(id: string) {
  return id
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(" ");
}

export function angleTo(from: Point, to: Point) {
  const degrees = (Math.atan2(to.x - from.x, -(to.y - from.y)) * 180) / Math.PI;
  return (degrees + 360) % 360;
}

export function heading(facing: number): Point {
  const radians = (facing * Math.PI) / 180;
  return { x: Math.sin(radians), y: -Math.cos(radians) };
}

// --- Polygon geometry -------------------------------------------------------

export const rectangle = (x: number, y: number, w: number, h: number): Point[] => [
  { x, y },
  { x: x + w, y },
  { x: x + w, y: y + h },
  { x, y: y + h },
];

export function bounds(points: Point[]): Rect {
  if (!points.length) return { x: 0, y: 0, w: 1, h: 1 };
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
}

export const planBounds = (rooms: PlanRoom[]) => bounds(rooms.flatMap((room) => room.outline));

export function edges(outline: Point[]): [Point, Point][] {
  return outline.map((p, i) => [p, outline[(i + 1) % outline.length]]);
}

export function area(outline: Point[]) {
  let sum = 0;
  for (const [a, b] of edges(outline)) sum += a.x * b.y - b.x * a.y;
  return Math.abs(sum) / 2;
}

// contains() and rayToWall() run thousands of times for every coverage, so
// they walk the outline in place rather than building its edges first.
export function contains(outline: Point[], p: Point) {
  let inside = false;
  for (let i = 0, j = outline.length - 1; i < outline.length; j = i++) {
    const a = outline[j];
    const b = outline[i];
    if (a.y > p.y !== b.y > p.y && p.x < ((b.x - a.x) * (p.y - a.y)) / (b.y - a.y) + a.x) inside = !inside;
  }
  return inside;
}

function closestOnSegment(p: Point, a: Point, b: Point): Point {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const length = dx * dx + dy * dy;
  const t = length ? Math.min(1, Math.max(0, ((p.x - a.x) * dx + (p.y - a.y) * dy) / length)) : 0;
  return { x: a.x + dx * t, y: a.y + dy * t };
}

const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);

function wallDistance(outline: Point[], p: Point) {
  return Math.min(...edges(outline).map(([a, b]) => distance(p, closestOnSegment(p, a, b))));
}

/** The point inside the room that lies farthest from its walls, for labels. */
export function labelPoint(outline: Point[]): Point {
  const box = bounds(outline);
  let best = { x: box.x + box.w / 2, y: box.y + box.h / 2 };
  let room = contains(outline, best) ? wallDistance(outline, best) : -1;
  const step = Math.max(0.15, Math.max(box.w, box.h) / 30);
  for (let x = box.x + step / 2; x < box.x + box.w; x += step) {
    for (let y = box.y + step / 2; y < box.y + box.h; y += step) {
      const p = { x, y };
      if (!contains(outline, p)) continue;
      const d = wallDistance(outline, p);
      if (d > room + 0.05) {
        room = d;
        best = p;
      }
    }
  }
  return best;
}

function inwardNormal(outline: Point[], a: Point, b: Point): Point {
  const length = distance(a, b) || 1;
  const n = { x: -(b.y - a.y) / length, y: (b.x - a.x) / length };
  const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  return contains(outline, { x: mid.x + n.x * 0.02, y: mid.y + n.y * 0.02 }) ? n : { x: -n.x, y: -n.y };
}

/** Keeps a point inside the room, at least `margin` away from the nearest wall. */
export function keepInside(outline: Point[], p: Point, margin = 0.12): Point {
  if (contains(outline, p) && wallDistance(outline, p) >= margin - EPS) return p;
  let best: { q: Point; n: Point; d: number } | null = null;
  for (const [a, b] of edges(outline)) {
    const q = closestOnSegment(p, a, b);
    const d = distance(p, q);
    if (!best || d < best.d) best = { q, n: inwardNormal(outline, a, b), d };
  }
  return best ? { x: best.q.x + best.n.x * margin, y: best.q.y + best.n.y * margin } : p;
}

/** Distance along a ray until it hits a wall of the room. */
function rayToWall(outline: Point[], p: Point, d: Point) {
  let t = Infinity;
  for (let i = 0; i < outline.length; i++) {
    const a = outline[i];
    const b = outline[(i + 1) % outline.length];
    const ex = b.x - a.x;
    const ey = b.y - a.y;
    const denom = d.x * ey - d.y * ex;
    if (Math.abs(denom) < 1e-12) continue;
    const ax = a.x - p.x;
    const ay = a.y - p.y;
    const along = (ax * ey - ay * ex) / denom;
    const s = (ax * d.y - ay * d.x) / denom;
    if (along > EPS && s >= -EPS && s <= 1 + EPS) t = Math.min(t, along);
  }
  return t;
}

const orient = (o: Point, a: Point, b: Point) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
const within = (p: Point, a: Point, b: Point) =>
  Math.min(a.x, b.x) - EPS <= p.x && p.x <= Math.max(a.x, b.x) + EPS && Math.min(a.y, b.y) - EPS <= p.y && p.y <= Math.max(a.y, b.y) + EPS;

function touches(a: Point, b: Point, c: Point, d: Point) {
  const d1 = orient(c, d, a);
  const d2 = orient(c, d, b);
  const d3 = orient(a, b, c);
  const d4 = orient(a, b, d);
  if (((d1 > EPS && d2 < -EPS) || (d1 < -EPS && d2 > EPS)) && ((d3 > EPS && d4 < -EPS) || (d3 < -EPS && d4 > EPS))) return true;
  return (
    (Math.abs(d1) <= EPS && within(a, c, d)) ||
    (Math.abs(d2) <= EPS && within(b, c, d)) ||
    (Math.abs(d3) <= EPS && within(c, a, b)) ||
    (Math.abs(d4) <= EPS && within(d, a, b))
  );
}

/** Walls along the axes, none shorter than 30 cm, and no wall touching another. */
export function isValid(outline: Point[]) {
  const n = outline.length;
  if (n < 4 || area(outline) < 1) return false;
  const sides = edges(outline);
  for (const [a, b] of sides) {
    if (Math.abs(a.x - b.x) > EPS && Math.abs(a.y - b.y) > EPS) return false;
    if (distance(a, b) < MIN_EDGE - EPS) return false;
  }
  for (let i = 0; i < n; i++) {
    for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue;
      if (touches(sides[i][0], sides[i][1], sides[j][0], sides[j][1])) return false;
    }
  }
  return true;
}

/** Drops repeated corners and corners in the middle of a straight wall. */
export function simplify(outline: Point[]): Point[] {
  let points = outline.map((p) => ({ x: round1(p.x), y: round1(p.y) }));
  for (let changed = true; changed && points.length > 4; ) {
    changed = false;
    for (let i = 0; i < points.length; i++) {
      const prev = points[(i - 1 + points.length) % points.length];
      const p = points[i];
      const next = points[(i + 1) % points.length];
      if (distance(prev, p) < EPS || Math.abs(orient(prev, p, next)) < EPS) {
        points = points.filter((_, k) => k !== i);
        changed = true;
        break;
      }
    }
  }
  return points;
}

// --- Regions ----------------------------------------------------------------
// Reshaping works on areas rather than corner lists: every wall coordinate
// involved cuts the plane into a grid, each cell is in or out, and the new
// outline runs around the cells that are in. This keeps walls square and
// lets a wing pass through the room and come out on the other side.

type Box = { x1: number; y1: number; x2: number; y2: number };

const span = (a: Point, b: Point): Box => ({
  x1: Math.min(a.x, b.x),
  y1: Math.min(a.y, b.y),
  x2: Math.max(a.x, b.x),
  y2: Math.max(a.y, b.y),
});
const inBox = (box: Box, p: Point) => p.x > box.x1 && p.x < box.x2 && p.y > box.y1 && p.y < box.y2;
const grid = (values: number[]) => [...new Set(values.map((v) => Math.round(v * 1e6) / 1e6))].sort((a, b) => a - b);

function signedArea(outline: Point[]) {
  let sum = 0;
  for (const [a, b] of edges(outline)) sum += a.x * b.y - b.x * a.y;
  return sum / 2;
}

/** Starts the outline at its top left corner, so equal shapes have equal corner lists. */
function fromTopLeft(outline: Point[]): Point[] {
  let first = 0;
  outline.forEach((p, i) => {
    const q = outline[first];
    if (p.y < q.y - EPS || (Math.abs(p.y - q.y) < EPS && p.x < q.x)) first = i;
  });
  return [...outline.slice(first), ...outline.slice(0, first)];
}

/**
 * The outline around every cell whose centre is `inside`, running clockwise on
 * screen like all outlines here. Null unless the cells form one piece without
 * holes, and without two parts that meet only at a corner.
 */
function region(outline: Point[], boxes: Box[], inside: (p: Point) => boolean): Point[] | null {
  const xs = grid([...outline.map((p) => p.x), ...boxes.flatMap((box) => [box.x1, box.x2])]);
  const ys = grid([...outline.map((p) => p.y), ...boxes.flatMap((box) => [box.y1, box.y2])]);
  const cols = xs.length - 1;
  const rows = ys.length - 1;
  const cells: boolean[] = [];
  for (let j = 0; j < rows; j++) {
    for (let i = 0; i < cols; i++) cells.push(inside({ x: (xs[i] + xs[i + 1]) / 2, y: (ys[j] + ys[j + 1]) / 2 }));
  }
  const filled = (i: number, j: number) => i >= 0 && j >= 0 && i < cols && j < rows && cells[j * cols + i];
  const vertex = (i: number, j: number) => j * (cols + 1) + i;
  const next = new Map<number, number>();
  let pinched = false;
  const link = (from: number, to: number) => {
    if (next.has(from)) pinched = true;
    next.set(from, to);
  };
  for (let j = 0; j < rows; j++) {
    for (let i = 0; i < cols; i++) {
      if (!filled(i, j)) continue;
      if (!filled(i, j - 1)) link(vertex(i, j), vertex(i + 1, j));
      if (!filled(i + 1, j)) link(vertex(i + 1, j), vertex(i + 1, j + 1));
      if (!filled(i, j + 1)) link(vertex(i + 1, j + 1), vertex(i, j + 1));
      if (!filled(i - 1, j)) link(vertex(i, j + 1), vertex(i, j));
    }
  }
  if (pinched || !next.size) return null;
  const start = next.keys().next().value as number;
  const loop: Point[] = [];
  for (let at = start; ; ) {
    loop.push({ x: xs[at % (cols + 1)], y: ys[Math.floor(at / (cols + 1))] });
    at = next.get(at) as number;
    if (at === start || loop.length > next.size) break;
  }
  if (loop.length !== next.size) return null;
  const corners = loop.filter((p, k) => {
    const prev = loop[(k - 1 + loop.length) % loop.length];
    const after = loop[(k + 1) % loop.length];
    return Math.abs(orient(prev, p, after)) > EPS;
  });
  return fromTopLeft(corners);
}

/** Moves devices that ended up outside the walls back in. */
function settle(room: PlanRoom): PlanRoom {
  return {
    ...room,
    devices: room.devices.map((device) => {
      const p = keepInside(room.outline, device);
      return p === device ? device : { ...device, x: p.x, y: p.y };
    }),
  };
}

// --- The suggestion ---------------------------------------------------------

/**
 * Lays the rooms out along the hallway: rooms of a typical size for their name
 * sit above and below it, the front door is at its far end.
 */
export function suggest(home: RecognizedRoom[]): PlanRoom[] {
  const hall = home.find((room) => isCorridor(room.name));
  const rows: { room: RecognizedRoom; w: number }[][] = [[], []];
  const width = (row: { w: number }[]) => round1(row.reduce((sum, item) => sum + item.w, 0));
  home
    .filter((room) => room !== hall)
    .map((room) => ({ room, w: Math.max(2.4, round1(typicalArea(room.name) / DEPTH)) }))
    .sort((a, b) => b.w - a.w)
    .forEach((item) => (width(rows[0]) <= width(rows[1]) ? rows[0] : rows[1]).push(item));

  const gap = hall ? HALL : 0;
  const rooms: PlanRoom[] = [];
  rows.forEach((row, index) => {
    let x = 0;
    for (const { room, w } of row) {
      rooms.push(blank(room, rectangle(x, index ? DEPTH + gap : 0, w, DEPTH), false));
      x = round1(x + w);
    }
  });
  if (hall) {
    const span = Math.max(width(rows[0]), width(rows[1]));
    rooms.push(blank(hall, rectangle(0, DEPTH, round1(span + ENTRY), HALL), true));
  }

  const openings = doors(rooms);
  return home.map((source) => {
    const room = rooms.find((candidate) => candidate.id === source.id)!;
    return { ...room, devices: furnish(source, room, openings) };
  });
}

function blank(source: RecognizedRoom, outline: Point[], corridor: boolean): PlanRoom {
  return { id: source.id, name: source.name, corridor, extra: false, outline, devices: [] };
}

type Side = "top" | "bottom" | "left" | "right";

const opposite: Record<Side, Side> = { top: "bottom", bottom: "top", left: "right", right: "left" };

function sideOf(room: Rect, door: Door | undefined): Side {
  if (!door) return "top";
  if (door.vertical) return Math.abs(door.x - room.x) < NEAR ? "left" : "right";
  return Math.abs(door.y - room.y) < NEAR ? "top" : "bottom";
}

function alongWall(room: Rect, side: Side, t: number, inset: number): Point {
  if (side === "top") return { x: room.x + room.w * t, y: room.y + inset };
  if (side === "bottom") return { x: room.x + room.w * t, y: room.y + room.h - inset };
  if (side === "left") return { x: room.x + inset, y: room.y + room.h * t };
  return { x: room.x + room.w - inset, y: room.y + room.h * t };
}

function farthest(points: Point[], from: Point) {
  return points.reduce((best, p) => (distance(p, from) > distance(best, from) + 1e-6 ? p : best));
}

function mainDoor(room: PlanRoom, openings: Door[]) {
  const own = openings.filter((door) => door.rooms.includes(room.id));
  return room.corridor ? (own.find((door) => door.rooms[1] === null) ?? own[0]) : own[0];
}

/** Moves a point from the middle of a door into the room. */
export function inward(room: PlanRoom, door: Door, by: number): Point {
  const candidates = door.vertical
    ? [{ x: door.x + by, y: door.y }, { x: door.x - by, y: door.y }]
    : [{ x: door.x, y: door.y + by }, { x: door.x, y: door.y - by }];
  return candidates.find((p) => contains(room.outline, p)) ?? candidates[0];
}

export function fixtureFor(id: string, corridor: boolean): Fixture {
  if (corridor || /decke|ceiling|pendel|essential|spot|panel/i.test(id)) return "ceiling";
  if (/steh|floor/i.test(id)) return "floor";
  return "table";
}

function furnish(source: RecognizedRoom, room: PlanRoom, openings: Door[]): Device[] {
  const box = bounds(room.outline);
  const entry = mainDoor(room, openings);
  const side = sideOf(box, entry);
  const center = { x: box.x + box.w / 2, y: box.y + box.h / 2 };
  const doorPoint = entry ? { x: entry.x, y: entry.y } : alongWall(box, side, 0.5, 0);
  const long = box.w >= box.h;

  const ceiling = source.lamps.filter((id) => fixtureFor(id, room.corridor) === "ceiling");
  const standing = source.lamps.filter((id) => !ceiling.includes(id));
  const lamps: Device[] = [
    ...ceiling.map((id, i) => {
      const t = (i + 0.5) / ceiling.length;
      return lamp(id, "ceiling", long ? box.x + box.w * t : center.x, long ? center.y : box.y + box.h * t);
    }),
    ...standing.map((id, i) => {
      const p = alongWall(box, opposite[side], (i + 1) / (standing.length + 1), 0.4);
      return lamp(id, fixtureFor(id, false), p.x, p.y);
    }),
  ];

  const taken: Point[] = [];
  const sensors = source.sensors.map(({ id, detects }) => {
    let spot: Point;
    let towards: Point = center;
    if (/door|tür|tuer|eingang|entr/i.test(id) && entry) {
      const start = inward(room, entry, INSET);
      const vertical = side === "left" || side === "right";
      const shift = (vertical ? center.y >= doorPoint.y : center.x >= doorPoint.x) ? 0.55 : -0.55;
      spot = keepInside(room.outline, vertical ? { x: start.x, y: start.y + shift } : { x: start.x + shift, y: start.y }, INSET);
      if (room.corridor) towards = alongWall(box, opposite[side], 0.5, 0);
    } else if (room.corridor) {
      spot = alongWall(box, opposite[side], 0.5, INSET);
      towards = doorPoint;
    } else {
      const wall = detects === "presence" ? side : opposite[side];
      const corners = [alongWall(box, wall, 0, INSET), alongWall(box, wall, 1, INSET)];
      spot = farthest(corners.map((p) => keepInside(room.outline, p, INSET)), doorPoint);
    }
    while (taken.some((p) => distance(p, spot) < 0.35)) {
      spot = { x: spot.x + (center.x - spot.x) * 0.3, y: spot.y + (center.y - spot.y) * 0.3 };
    }
    taken.push(spot);
    const sensor: Device = { id, kind: "sensor", detects, ...spot, z: detects === "presence" ? 2 : 2.1, facing: 0 };
    sensor.facing = Math.round(angleTo(spot, towards));
    return sensor;
  });
  return [...lamps, ...sensors];
}

function lamp(id: string, fixture: Fixture, x: number, y: number): Device {
  return { id, kind: "lamp", fixture, x, y, z: FIXTURE_HEIGHT[fixture], facing: 0 };
}

// --- Doors and walls --------------------------------------------------------

const isHorizontal = ([a, b]: [Point, Point]) => Math.abs(a.y - b.y) < EPS;

/** How far two walls on the same line run side by side. */
function sideBySide(edge: [Point, Point], other: [Point, Point]) {
  const vertical = !isHorizontal(edge);
  if (vertical === isHorizontal(other)) return null;
  const at = vertical ? edge[0].x : edge[0].y;
  if (Math.abs(at - (vertical ? other[0].x : other[0].y)) >= NEAR) return null;
  const along = (p: Point) => (vertical ? p.y : p.x);
  const lo = Math.max(Math.min(along(edge[0]), along(edge[1])), Math.min(along(other[0]), along(other[1])));
  const hi = Math.min(Math.max(along(edge[0]), along(edge[1])), Math.max(along(other[0]), along(other[1])));
  return hi > lo ? { lo, hi, at, vertical } : null;
}

/** With a hallway every room that touches it gets a door to it, and the hallway gets the front door. */
export function doors(rooms: PlanRoom[]): Door[] {
  const halls = rooms.filter((room) => room.corridor);
  const result: Door[] = [];
  rooms.forEach((a, i) => {
    for (const b of rooms.slice(i + 1)) {
      if (halls.length && a.corridor === b.corridor) continue;
      let wall: ReturnType<typeof sideBySide> = null;
      for (const ea of edges(a.outline)) {
        for (const eb of edges(b.outline)) {
          const shared = sideBySide(ea, eb);
          if (shared && (!wall || shared.hi - shared.lo > wall.hi - wall.lo)) wall = shared;
        }
      }
      if (!wall || wall.hi - wall.lo < 1.1) continue;
      const along = (wall.lo + wall.hi) / 2;
      result.push({
        x: wall.vertical ? wall.at : along,
        y: wall.vertical ? along : wall.at,
        vertical: wall.vertical,
        width: Math.min(0.9, round1(wall.hi - wall.lo - 0.2)),
        rooms: [a.id, b.id],
      });
    }
  });
  for (const hall of halls) {
    const front = frontDoor(hall, rooms);
    if (front) result.push(front);
  }
  return result;
}

/** The front door sits in the hallway's shortest wall that no other room touches. */
function frontDoor(hall: PlanRoom, rooms: PlanRoom[]): Door | null {
  const others = rooms.filter((room) => room.id !== hall.id).flatMap((room) => edges(room.outline));
  const free = edges(hall.outline).filter(
    (edge) =>
      distance(edge[0], edge[1]) >= 1 &&
      !others.some((other) => {
        const shared = sideBySide(edge, other);
        return shared !== null && shared.hi - shared.lo > 0.2;
      }),
  );
  if (!free.length) return null;
  const [a, b] = free.sort((p, q) => {
    const length = distance(p[0], p[1]) - distance(q[0], q[1]);
    if (Math.abs(length) > EPS) return length;
    return q[0].x + q[1].x - (p[0].x + p[1].x) || p[0].y + p[1].y - (q[0].y + q[1].y);
  })[0];
  return {
    x: (a.x + b.x) / 2,
    y: (a.y + b.y) / 2,
    vertical: !isHorizontal([a, b]),
    width: Math.min(1, round1(distance(a, b) - 0.3)),
    rooms: [hall.id, null],
  };
}

/** The walls of a room, with gaps where its doors are. */
export function walls(room: PlanRoom, openings: Door[]): Wall[] {
  return edges(room.outline).flatMap(([a, b]) => {
    const vertical = !isHorizontal([a, b]);
    const across = vertical ? a.x : a.y;
    const along = (p: Point) => (vertical ? p.y : p.x);
    const from = Math.min(along(a), along(b));
    const to = Math.max(along(a), along(b));
    const segment = (s: number, e: number): Wall =>
      vertical ? { x1: across, y1: s, x2: across, y2: e } : { x1: s, y1: across, x2: e, y2: across };
    const gaps = openings
      .filter(
        (d) =>
          d.rooms.includes(room.id) &&
          d.vertical === vertical &&
          Math.abs((vertical ? d.x : d.y) - across) < NEAR &&
          along(d) > from &&
          along(d) < to,
      )
      .map((d) => [along(d) - d.width / 2, along(d) + d.width / 2])
      .sort((p, q) => p[0] - q[0]);
    const pieces: Wall[] = [];
    let start = from;
    for (const [lo, hi] of gaps) {
      if (lo > start) pieces.push(segment(start, Math.min(lo, to)));
      start = Math.max(start, hi);
    }
    if (to > start) pieces.push(segment(start, to));
    return pieces;
  });
}

// --- What the sensors see ---------------------------------------------------

/** Whether a sensor sees a point: in range, inside its angle and not behind a wall. */
export function covers(sensor: Device, p: Point, outline?: Point[]) {
  const field = FIELD[sensor.detects ?? "motion"];
  const d = distance(sensor, p);
  if (d > field.range) return false;
  if (d < 0.05) return true;
  const off = Math.abs(((angleTo(sensor, p) - sensor.facing + 540) % 360) - 180);
  if (off > field.angle / 2) return false;
  if (!outline) return true;
  return rayToWall(outline, sensor, { x: (p.x - sensor.x) / d, y: (p.y - sensor.y) / d }) >= d - 1e-6;
}

/** The centres of the grid cells that lie on the floor. */
function samples(outline: Point[], step: number): Point[] {
  const box = bounds(outline);
  const points: Point[] = [];
  for (let x = box.x + step / 2; x < box.x + box.w; x += step) {
    for (let y = box.y + step / 2; y < box.y + box.h; y += step) {
      if (contains(outline, { x, y })) points.push({ x, y });
    }
  }
  return points;
}

const coverageCache = new Map<string, number>();

/** Share of the floor that at least one sensor sees. */
export function coverage(outline: Point[], sensors: Device[], step = 0.1) {
  if (!sensors.length) return 0;
  // Every edit renders the whole plan again, so the rooms that did not change come from here.
  const key = JSON.stringify([outline, sensors.map((s) => [s.x, s.y, s.facing, s.detects]), step]);
  const cached = coverageCache.get(key);
  if (cached !== undefined) return cached;
  const points = samples(outline, step);
  const seen = points.filter((p) => sensors.some((sensor) => covers(sensor, p, outline))).length;
  const share = points.length ? seen / points.length : 0;
  if (coverageCache.size > 500) coverageCache.clear();
  coverageCache.set(key, share);
  return share;
}

/** The edge of the field of view on the floor, cut off by the room's walls. */
export function fan(sensor: Device, outline: Point[], steps = 48): Point[] {
  const field = FIELD[sensor.detects ?? "motion"];
  const points: Point[] = [];
  for (let i = 0; i <= steps; i++) {
    const d = heading(sensor.facing - field.angle / 2 + (field.angle * i) / steps);
    const t = Math.min(field.range, rayToWall(outline, sensor, d));
    points.push({ x: sensor.x + d.x * t, y: sensor.y + d.y * t });
  }
  return points;
}

const spotCache = new Map<string, { sensor: Device; share: number }>();

/** Tries places along the walls and keeps the one that sees most of the room and its doors. */
export function bestSpot(room: PlanRoom, openings: Door[], detects: Detects = "motion") {
  const own = openings.filter((door) => door.rooms.includes(room.id));
  const key = JSON.stringify([room.outline, own, detects]);
  const cached = spotCache.get(key);
  if (cached) return cached;

  const spots: Point[] = [];
  for (const [a, b] of edges(room.outline)) {
    const n = inwardNormal(room.outline, a, b);
    const length = distance(a, b);
    for (let t = INSET; t <= length - INSET + EPS; t += 0.4) {
      spots.push({ x: a.x + ((b.x - a.x) * t) / length + n.x * INSET, y: a.y + ((b.y - a.y) * t) / length + n.y * INSET });
    }
  }
  const field = FIELD[detects];
  const floor = samples(room.outline, 0.25);
  const entries = own.map((door) => inward(room, door, 0.4));
  const angles = new Float64Array(floor.length);
  let best: { sensor: Device; score: number } | null = null;
  for (const spot of spots) {
    if (!contains(room.outline, spot)) continue;
    // Which floor a spot sees past the walls does not depend on where it faces,
    // so it is worked out once per spot. The rest is the same test as covers().
    let near = 0;
    let count = 0;
    for (const p of floor) {
      const d = distance(spot, p);
      if (d > field.range) continue;
      if (d < 0.05) near++;
      else if (rayToWall(room.outline, spot, { x: (p.x - spot.x) / d, y: (p.y - spot.y) / d }) >= d - 1e-6) {
        angles[count++] = angleTo(spot, p);
      }
    }
    for (let facing = 0; facing < 360; facing += 15) {
      const ahead = heading(facing);
      if (!contains(room.outline, { x: spot.x + ahead.x * 0.6, y: spot.y + ahead.y * 0.6 })) continue;
      const sensor: Device = { id: "suggestion", kind: "sensor", detects, ...spot, z: 2.1, facing };
      let seen = near;
      for (let k = 0; k < count; k++) if (Math.abs(((angles[k] - facing + 540) % 360) - 180) <= field.angle / 2) seen++;
      const doorsSeen = entries.filter((entry) => covers(sensor, entry, room.outline)).length;
      const score = (floor.length ? seen / floor.length : 0) + (0.2 * doorsSeen) / Math.max(1, own.length);
      if (!best || score > best.score + 1e-9) best = { sensor, score };
    }
  }
  const box = bounds(room.outline);
  const sensor = best?.sensor ?? { id: "suggestion", kind: "sensor", detects, x: box.x + box.w / 2, y: box.y + box.h / 2, z: 2.1, facing: 0 };
  const result = { sensor, share: coverage(room.outline, [sensor]) };
  if (spotCache.size > 200) spotCache.clear();
  spotCache.set(key, result);
  return result;
}

/** Overlapping floor of two rooms in square metres, measured on a 10 cm grid. */
export function overlap(a: PlanRoom, b: PlanRoom) {
  const ba = bounds(a.outline);
  const bb = bounds(b.outline);
  const left = Math.max(ba.x, bb.x);
  const right = Math.min(ba.x + ba.w, bb.x + bb.w);
  const top = Math.max(ba.y, bb.y);
  const bottom = Math.min(ba.y + ba.h, bb.y + bb.h);
  if (right - left <= 0.05 || bottom - top <= 0.05) return 0;
  let cells = 0;
  for (let x = left + 0.05; x < right; x += 0.1) {
    for (let y = top + 0.05; y < bottom; y += 0.1) {
      if (contains(a.outline, { x, y }) && contains(b.outline, { x, y })) cells++;
    }
  }
  return cells * 0.01;
}

const percent = (share: number) => `${Math.round(share * 100)} %`;

export function analyse(room: PlanRoom, rooms: PlanRoom[], openings: Door[]): Analysis {
  const hints: Hint[] = [];
  for (const other of rooms) {
    if (other.id !== room.id && overlap(room, other) > 0.1) hints.push({ tone: "warn", text: `Überlappt mit ${other.name}.` });
  }
  const connected = openings.some((door) => door.rooms.includes(room.id));
  const hall = rooms.find((other) => other.corridor);
  if (!connected && hall && !room.corridor) {
    hints.push({ tone: "warn", text: `Noch keine Tür Richtung ${hall.name}. Schieb den Raum an die Wand, dann entsteht eine.` });
  }
  if (room.extra) return { share: null, hints, ghost: null };

  const sensors = room.devices.filter((device) => device.kind === "sensor");
  if (!sensors.length) {
    const ghost = bestSpot(room, openings);
    hints.push({
      tone: "info",
      text: `Noch kein Sensor. Am markierten Platz würde ein Bewegungsmelder etwa ${percent(ghost.share)} des Raums sehen.`,
    });
    return { share: null, hints, ghost };
  }

  const share = coverage(room.outline, sensors);
  if (share < 0.6) hints.push({ tone: "warn", text: `Nur ${percent(share)} des Raums sind im Blick.` });
  for (const door of openings.filter((d) => d.rooms.includes(room.id))) {
    if (sensors.some((sensor) => covers(sensor, inward(room, door, 0.4), room.outline))) continue;
    const other = door.rooms.find((id) => id !== room.id);
    const name = other ? rooms.find((r) => r.id === other)?.name : null;
    hints.push({
      tone: "warn",
      text: name ? `Die Tür Richtung ${name} liegt außerhalb des Sichtfelds.` : "Die Wohnungstür liegt außerhalb des Sichtfelds.",
    });
  }
  return { share, hints, ghost: null };
}

// --- Editing ----------------------------------------------------------------

function otherCorners(rooms: PlanRoom[], id: string) {
  const others = rooms.filter((room) => room.id !== id).flatMap((room) => room.outline);
  return { xs: others.map((p) => p.x), ys: others.map((p) => p.y) };
}

function snapValue(value: number, lines: number[]) {
  let best = round1(value);
  let gap = SNAP;
  for (const line of lines) {
    if (Math.abs(line - value) < gap) {
      gap = Math.abs(line - value);
      best = line;
    }
  }
  return round1(best);
}

/** A shift that lines one of the room's walls up with a wall of another room, or keeps it on the 10 cm grid. */
function snapShift(own: number[], others: number[], shift: number) {
  let best = round1(own[0] + shift) - own[0];
  let gap = SNAP;
  for (const value of own) {
    for (const other of others) {
      if (Math.abs(other - (value + shift)) < gap) {
        gap = Math.abs(other - (value + shift));
        best = other - value;
      }
    }
  }
  return best;
}

/** Moves a room so that its first corner lands near (x, y) and its walls click onto the walls of the others. */
export function moveRoom(rooms: PlanRoom[], room: PlanRoom, x: number, y: number): PlanRoom {
  const { xs, ys } = otherCorners(rooms, room.id);
  const dx = round1(snapShift(room.outline.map((p) => p.x), xs, x - room.outline[0].x));
  const dy = round1(snapShift(room.outline.map((p) => p.y), ys, y - room.outline[0].y));
  if (!dx && !dy) return room;
  return {
    ...room,
    outline: room.outline.map((p) => ({ x: round1(p.x + dx), y: round1(p.y + dy) })),
    devices: room.devices.map((device) => ({ ...device, x: device.x + dx, y: device.y + dy })),
  };
}

export type Handle = { kind: "wall" | "corner"; index: number };
type Reshape = (at: Point) => Point[] | null;

/** The unit vector from a wall into the room. Walls run clockwise, so the room lies to their right. */
function into(a: Point, b: Point): Point {
  const length = distance(a, b) || 1;
  return { x: -(b.y - a.y) / length, y: (b.x - a.x) / length };
}

/**
 * Pushing or pulling a wall. The end wall of a wing carries the wing along:
 * pushed into the rest of the room the wing disappears, pushed through it the
 * wing comes out on the other side. Other walls add or remove a strip.
 */
function wallReshape(outline: Point[], index: number): Reshape {
  const n = outline.length;
  const a = outline[index];
  const b = outline[(index + 1) % n];
  const before = outline[(index - 1 + n) % n];
  const after = outline[(index + 2) % n];
  const horizontal = Math.abs(a.y - b.y) < EPS;
  const normal = into(a, b);
  const depth = (p: Point) => (p.x - a.x) * normal.x + (p.y - a.y) * normal.y;
  const [lo, hi] = horizontal ? [Math.min(a.x, b.x), Math.max(a.x, b.x)] : [Math.min(a.y, b.y), Math.max(a.y, b.y)];
  const strip = (from: number, to: number): Box =>
    horizontal
      ? span({ x: lo, y: a.y + normal.y * from }, { x: hi, y: a.y + normal.y * to })
      : span({ x: a.x + normal.x * from, y: lo }, { x: a.x + normal.x * to, y: hi });

  // How far the room reaches behind this wall before another wall crosses it.
  let reach = Infinity;
  for (const [p, q] of edges(outline)) {
    if (horizontal !== Math.abs(p.y - q.y) < EPS) continue;
    const [plo, phi] = horizontal ? [Math.min(p.x, q.x), Math.max(p.x, q.x)] : [Math.min(p.y, q.y), Math.max(p.y, q.y)];
    if (Math.min(hi, phi) - Math.max(lo, plo) > EPS && depth(p) > EPS) reach = Math.min(reach, depth(p));
  }
  // A wing: both side walls run into the room and the shorter one ends before the far wall.
  const wing = Math.min(depth(before), depth(after));
  const isWing = wing > EPS && wing < reach - EPS;

  return (at) => {
    const d = horizontal ? (at.y - a.y) * normal.y : (at.x - a.x) * normal.x;
    if (isWing) {
      const old = strip(0, wing);
      const moved = strip(Math.min(d, wing), Math.max(d, wing));
      return region(outline, [old, moved], (p) => (contains(outline, p) && !inBox(old, p)) || inBox(moved, p));
    }
    if (d < 0) {
      const added = strip(d, 0);
      return region(outline, [added], (p) => contains(outline, p) || inBox(added, p));
    }
    const removed = strip(0, Math.min(d, reach));
    return region(outline, [removed], (p) => contains(outline, p) && !inBox(removed, p));
  };
}

/**
 * Dragging a corner. An outer corner pushed into the room cuts that corner out,
 * which turns a rectangle into an L; dragged anywhere else both of its walls
 * follow. An inner corner resizes its notch and closes it when it leaves the room.
 */
function cornerReshape(outline: Point[], index: number): Reshape {
  const n = outline.length;
  const prev = outline[(index - 1 + n) % n];
  const v = outline[index];
  const next = outline[(index + 1) % n];

  if (orient(prev, v, next) < 0) {
    const far = Math.abs(prev.y - v.y) < EPS ? { x: prev.x, y: next.y } : { x: next.x, y: prev.y };
    const was = span(v, far);
    return (at) => {
      const now = span(at, far);
      return region(outline, [was, now], (p) => {
        const opened = inBox(now, p) && !inBox(was, p);
        const closed = inBox(was, p) && !inBox(now, p);
        return (contains(outline, p) || closed) && !opened;
      });
    };
  }

  const first = into(prev, v);
  const second = into(v, next);
  return (at) => {
    const d1 = (at.x - v.x) * first.x + (at.y - v.y) * first.y;
    const d2 = (at.x - v.x) * second.x + (at.y - v.y) * second.y;
    if (d1 >= MIN_EDGE - EPS && d2 >= MIN_EDGE - EPS) {
      const notch = span(v, at);
      return region(outline, [notch], (p) => contains(outline, p) && !inBox(notch, p));
    }
    // A slight push inwards along the other wall is ignored, so the corner slides cleanly along it.
    const k1 = d1 > 0 && d1 < MIN_EDGE ? 0 : d1;
    const k2 = d2 > 0 && d2 < MIN_EDGE ? 0 : d2;
    const to = { x: round1(v.x + first.x * k1 + second.x * k2), y: round1(v.y + first.y * k1 + second.y * k2) };
    const moved = outline.map((p) => ({ ...p }));
    const [vertical, flat] = Math.abs(prev.x - v.x) < EPS ? [index - 1, index + 1] : [index + 1, index - 1];
    moved[index] = to;
    moved[(vertical + n) % n].x = to.x;
    moved[(flat + n) % n].y = to.y;
    return fromTopLeft(moved);
  };
}

/**
 * Starts reshaping a room at one of its handles. The returned function gives
 * the room for a pointer position, always worked out from the room as it was
 * when the drag began, or null where the shape would break.
 */
export function reshape(room: PlanRoom, handle: Handle): (p: Point, rooms: PlanRoom[]) => PlanRoom | null {
  const n = room.outline.length;
  const turned = signedArea(room.outline) < 0;
  const outline = turned ? [...room.outline].reverse() : room.outline;
  const index = !turned ? handle.index : handle.kind === "corner" ? n - 1 - handle.index : (2 * n - 2 - handle.index) % n;
  const shape = handle.kind === "wall" ? wallReshape(outline, index) : cornerReshape(outline, index);
  const own = { xs: outline.map((p) => p.x), ys: outline.map((p) => p.y) };
  return (p, rooms) => {
    const { xs, ys } = otherCorners(rooms, room.id);
    const next = shape({ x: snapValue(p.x, [...xs, ...own.xs]), y: snapValue(p.y, [...ys, ...own.ys]) });
    return next && isValid(next) ? settle({ ...room, outline: next }) : null;
  };
}

/** How far from a wall a pointer still grabs it. */
export const GRIP = 0.22;
/** How far along a wall from either end a pointer grabs the corner instead. */
const CORNER_REACH = 0.4;

/**
 * A wall or corner under the pointer: the anchor is the point on the outline
 * that the drag should carry, and the axis is the direction it moves in.
 */
export type Grip = { room: PlanRoom; handle: Handle; anchor: Point; axis: Point };

/**
 * The wall or corner a drag starting at `p` would move, in any room. A wall
 * that two rooms share belongs to the room on the pointer's side of it.
 */
export function gripAt(rooms: PlanRoom[], p: Point): Grip | null {
  let best: { room: PlanRoom; index: number; along: number; length: number; gap: number; inside: boolean } | null = null;
  for (const room of rooms) {
    const inside = contains(room.outline, p);
    const sides = edges(room.outline);
    for (let index = 0; index < sides.length; index++) {
      const [a, b] = sides[index];
      const length = distance(a, b);
      if (length < 1e-9) continue;
      const along = Math.max(0, Math.min(length, ((p.x - a.x) * (b.x - a.x) + (p.y - a.y) * (b.y - a.y)) / length));
      const gap = distance(p, { x: a.x + ((b.x - a.x) * along) / length, y: a.y + ((b.y - a.y) * along) / length });
      if (gap > GRIP) continue;
      if (!best || (inside && !best.inside) || (inside === best.inside && gap < best.gap)) {
        best = { room, index, along, length, gap, inside };
      }
    }
  }
  if (!best) return null;
  const { room, index, along, length } = best;
  const outline = room.outline;
  const n = outline.length;
  const reach = Math.min(CORNER_REACH, length / 3);
  const corner = along < reach ? index : along > length - reach ? (index + 1) % n : null;
  if (corner !== null) {
    const before = into(outline[(corner - 1 + n) % n], outline[corner]);
    const after = into(outline[corner], outline[(corner + 1) % n]);
    return {
      room,
      handle: { kind: "corner", index: corner },
      anchor: outline[corner],
      axis: { x: before.x + after.x, y: before.y + after.y },
    };
  }
  const a = outline[index];
  const b = outline[(index + 1) % n];
  return {
    room,
    handle: { kind: "wall", index },
    anchor: { x: a.x + ((b.x - a.x) * along) / length, y: a.y + ((b.y - a.y) * along) / length },
    axis: into(a, b),
  };
}

/** Cleans the outline up once a drag is over. */
export function tidy(room: PlanRoom): PlanRoom {
  const outline = simplify(room.outline);
  return outline.length !== room.outline.length && isValid(outline) ? { ...room, outline } : room;
}

export function placeDevice(room: PlanRoom, p: Point): Point {
  return keepInside(room.outline, p, 0.1);
}

export function extraRoom(name: string, rooms: PlanRoom[]): PlanRoom {
  const size = typicalArea(name);
  const h = size <= 6 ? 2.4 : 3.6;
  const box = planBounds(rooms);
  const taken = new Set(rooms.map((room) => room.id));
  const base = name.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/[^a-z0-9]+/g, "_");
  let id = base;
  for (let n = 2; taken.has(id); n++) id = `${base}_${n}`;
  return {
    id,
    name,
    corridor: isCorridor(name),
    extra: true,
    outline: rectangle(round1(box.x + box.w + 0.8), round1(box.y), Math.max(1.6, round1(size / h)), h),
    devices: [],
  };
}

// --- Export -----------------------------------------------------------------

const num = (value: number) => String(round1(value));

/** The plan as the `floorplan` section that circadia.yaml could carry. */
export function toYaml(rooms: PlanRoom[], openings: Door[]) {
  const lines = ["floorplan:", `  wall_height: ${WALL_HEIGHT}`, "  rooms:"];
  for (const room of rooms) {
    lines.push(`    ${room.id}:`);
    if (room.extra) lines.push(`      name: ${room.name}`);
    lines.push(`      outline: [${room.outline.map((p) => `[${num(p.x)}, ${num(p.y)}]`).join(", ")}]`);
    const front = openings.find((door) => door.rooms[0] === room.id && door.rooms[1] === null);
    if (front) lines.push(`      front_door: [${num(front.x)}, ${num(front.y)}]`);
    for (const kind of ["lamp", "sensor"] as const) {
      const devices = room.devices.filter((device) => device.kind === kind);
      if (!devices.length) continue;
      lines.push(`      ${kind}s:`);
      for (const device of devices) {
        const at = `at: [${num(device.x)}, ${num(device.y)}, ${num(device.z)}]`;
        const extra = kind === "sensor" ? `, facing: ${Math.round(device.facing)}` : `, fixture: ${device.fixture ?? "ceiling"}`;
        lines.push(`        ${device.id}: {${at}${extra}}`);
      }
    }
  }
  return lines.join("\n");
}
