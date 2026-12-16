import assert from "node:assert/strict";
import test from "node:test";
import {
  analyse,
  area,
  bestSpot,
  bounds,
  contains,
  coverage,
  covers,
  doors,
  extraRoom,
  fan,
  gripAt,
  isValid,
  label,
  labelPoint,
  moveRoom,
  overlap,
  rectangle,
  reshape,
  simplify,
  suggest,
  toYaml,
  walls,
} from "../src/floorplan/plan.ts";
import { home } from "../src/floorplan/home.ts";

const byId = (rooms, id) => rooms.find((room) => room.id === id);
const room = (outline, extra = {}) => ({ id: "r", name: "Raum", corridor: false, extra: false, outline, devices: [], ...extra });
const drag = (r, kind, index, p) => reshape(r, { kind, index })(p, [r]);
const pts = (...coords) => coords.map(([x, y]) => ({ x, y }));
// A top arm from x 0 to 5 and a leg down the left side, notched at the bottom right.
const L = [
  { x: 0, y: 0 },
  { x: 5, y: 0 },
  { x: 5, y: 1.4 },
  { x: 1.4, y: 1.4 },
  { x: 1.4, y: 4 },
  { x: 0, y: 4 },
];

test("the suggestion puts every room next to the hallway without overlaps", () => {
  const rooms = suggest(home);
  assert.deepEqual(rooms.map((r) => r.id), ["arbeitszimmer", "flur", "schlafzimmer"]);
  for (const a of rooms) for (const b of rooms) if (a !== b) assert.equal(overlap(a, b), 0);
  const connected = doors(rooms).map((door) => door.rooms.map((id) => id ?? "outside").sort().join("-")).sort();
  assert.deepEqual(connected, ["arbeitszimmer-flur", "flur-outside", "flur-schlafzimmer"]);
});

test("suggested devices sit inside their room and sensors face into it", () => {
  const rooms = suggest(home);
  for (const r of rooms) for (const device of r.devices) assert.ok(contains(r.outline, device), device.id);
  const hall = byId(rooms, "flur");
  const box = bounds(hall.outline);
  const door = hall.devices.find((device) => device.id === "tuer");
  const other = hall.devices.find((device) => device.id === "bewegung");
  // The front door is at the right end: one sensor looks left from there, the other looks back.
  assert.ok(door.x > box.x + box.w / 2 && door.facing > 180);
  assert.ok(other.x < box.x + box.w / 2 && other.facing < 180);
  assert.deepEqual(analyse(hall, rooms, doors(rooms)).hints, []);
  const fixtures = byId(rooms, "schlafzimmer").devices.map((device) => device.fixture);
  assert.deepEqual(fixtures, ["ceiling", "table", "table", "table"]);
});

test("rooms without a sensor get the best place for one", () => {
  const rooms = suggest(home);
  const result = analyse(byId(rooms, "schlafzimmer"), rooms, doors(rooms));
  assert.equal(result.share, null);
  assert.ok(result.ghost.share > 0.7);
  assert.equal(result.hints[0].tone, "info");
  assert.ok(bestSpot(room(rectangle(0, 0, 3, 3)), []).share > 0.95);
});

test("walls hide what lies around the corner of an L", () => {
  // At the end of the top arm, looking left along it.
  const sensor = { id: "s", kind: "sensor", detects: "motion", x: 4.8, y: 0.7, z: 2, facing: 270 };
  const corner = { x: 0.7, y: 3.5 };
  assert.ok(contains(L, corner));
  assert.ok(!covers(sensor, corner, L));
  assert.ok(covers(sensor, { x: 1, y: 0.7 }, L));
  const share = coverage(L, [sensor]);
  assert.ok(share > 0.4 && share < 0.8, String(share));
  // Rays that pass just above the inner corner reach a little into the leg, but no farther.
  assert.ok(fan(sensor, L).every((p) => p.x >= -1e-9 && p.x <= 5 + 1e-9 && p.y >= -1e-9 && p.y < 1.75));
});

test("polygons know their area and label point", () => {
  assert.ok(Math.abs(area(L) - (5 * 1.4 + 1.4 * 2.6)) < 1e-9);
  assert.ok(contains(L, labelPoint(L)));
  assert.ok(isValid(L));
  assert.ok(!isValid([{ x: 0, y: 0 }, { x: 2, y: 2 }, { x: 0, y: 2 }, { x: 2, y: 0 }]));
  assert.deepEqual(simplify([{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 2, y: 0 }, { x: 2, y: 2 }, { x: 0, y: 2 }]).length, 4);
});

test("the end wall of a wing carries the wing through the room to the other side", () => {
  const r = room(L);
  // Wall 1 ends the top arm at x 5. Pulled out, the arm gets longer.
  assert.deepEqual(bounds(drag(r, "wall", 1, { x: 6.04, y: 0.7 }).outline), { x: 0, y: 0, w: 6, h: 4 });
  // Pushed into the leg, the arm disappears.
  assert.deepEqual(drag(r, "wall", 1, { x: 0.9, y: 0.7 }).outline, rectangle(0, 0, 1.4, 4));
  // Pushed through the leg, it comes out on the left.
  const flipped = pts([-2, 0], [1.4, 0], [1.4, 4], [0, 4], [0, 1.4], [-2, 1.4]);
  assert.deepEqual(drag(r, "wall", 1, { x: -2, y: 0.7 }).outline, flipped);
  // The same works on an outline that runs the other way round.
  const reversed = room([...L].reverse());
  assert.deepEqual(drag(reversed, "wall", 3, { x: -2, y: 0.7 }).outline, flipped);
});

test("other walls add or remove a strip", () => {
  const r = room(L);
  // Wall 2 is the underside of the arm: pushed up the arm gets thinner, pulled down thicker.
  assert.deepEqual(drag(r, "wall", 2, { x: 3, y: 1 }).outline, pts([0, 0], [5, 0], [5, 1], [1.4, 1], [1.4, 4], [0, 4]));
  assert.deepEqual(drag(r, "wall", 2, { x: 3, y: 2 }).outline, pts([0, 0], [5, 0], [5, 2], [1.4, 2], [1.4, 4], [0, 4]));
  // A rectangle cannot be pushed flat.
  assert.equal(drag(room(rectangle(0, 0, 4, 3)), "wall", 0, { x: 2, y: 3.5 }), null);
});

test("an outer corner pushed inwards cuts a notch, otherwise its walls follow", () => {
  const square = room(rectangle(0, 0, 4, 3));
  assert.deepEqual(drag(square, "corner", 1, { x: 2.5, y: 1 }).outline, pts([0, 0], [2.5, 0], [2.5, 1], [4, 1], [4, 3], [0, 3]));
  assert.deepEqual(drag(square, "corner", 1, { x: 5, y: -1 }).outline, rectangle(0, -1, 5, 4));
  // Sliding along the top wall only moves the side wall, even with a little slack.
  assert.deepEqual(drag(square, "corner", 1, { x: 3, y: 0.2 }).outline, rectangle(0, 0, 3, 3));
});

test("an inner corner resizes its notch and closes it outside the room", () => {
  const r = room(L);
  assert.deepEqual(drag(r, "corner", 3, { x: 3, y: 2.5 }).outline, pts([0, 0], [5, 0], [5, 2.5], [3, 2.5], [3, 4], [0, 4]));
  assert.deepEqual(drag(r, "corner", 3, { x: 6, y: 2 }).outline, rectangle(0, 0, 5, 4));
  // Devices stay inside when the room shrinks around them.
  const lamp = { id: "l", kind: "lamp", fixture: "ceiling", x: 4.5, y: 0.7, z: 2.4, facing: 0 };
  const shrunk = drag(room(L, { devices: [lamp] }), "wall", 1, { x: 3, y: 0.7 });
  assert.ok(contains(shrunk.outline, shrunk.devices[0]));
});

test("moving a room snaps to the others and carries its devices", () => {
  const rooms = suggest(home);
  const bedroom = byId(rooms, "schlafzimmer");
  const start = bedroom.outline[0];
  const moved = moveRoom(rooms, bedroom, start.x + 0.17, start.y + 0.04);
  assert.equal(moved.outline[0].y, start.y);
  const far = moveRoom(rooms, bedroom, 20.04, 30.06);
  assert.deepEqual([far.outline[0].x, far.outline[0].y], [20, 30.1]);
  for (const device of far.devices) assert.ok(contains(far.outline, device));
});

test("walls leave a gap for each door", () => {
  const rooms = suggest(home);
  const openings = doors(rooms);
  const hall = byId(rooms, "flur");
  const length = walls(hall, openings).reduce((sum, w) => sum + Math.hypot(w.x2 - w.x1, w.y2 - w.y1), 0);
  const box = bounds(hall.outline);
  const gaps = openings.filter((door) => door.rooms.includes("flur")).reduce((sum, door) => sum + door.width, 0);
  assert.ok(Math.abs(2 * (box.w + box.h) - gaps - length) < 1e-9);
});

test("extra rooms get a free id and the plan exports as YAML", () => {
  const rooms = suggest(home);
  const bath = extraRoom("Bad", rooms);
  assert.equal(bath.id, "bad");
  assert.equal(extraRoom("Bad", [...rooms, bath]).id, "bad_2");
  const yaml = toYaml([...rooms, bath], doors([...rooms, bath]));
  assert.match(yaml, /^floorplan:\n {2}wall_height: 2.5\n/);
  assert.match(yaml, /tuer: \{at: \[[\d.]+, [\d.]+, 2.1\], facing: \d+\}/);
  assert.match(yaml, /decke: \{at: \[[\d.]+, [\d.]+, 2.4\], fixture: ceiling\}/);
  assert.match(yaml, /front_door: /);
  assert.match(yaml, /name: Bad/);
  assert.equal(label("nachttisch_links"), "Nachttisch Links");
});

test("the pointer grabs the wall or corner it is near, on its own side of a shared wall", () => {
  const top = room(rectangle(0, 0, 4, 3), { id: "top" });
  const below = room(rectangle(0, 3, 4, 3), { id: "below" });
  const rooms = [top, below];
  const grab = (x, y) => {
    const grip = gripAt(rooms, { x, y });
    return grip && [grip.room.id, grip.handle.kind, grip.handle.index, grip.anchor.x, grip.anchor.y];
  };
  // Either side of the shared wall at y 3, with the anchor on the wall itself.
  assert.deepEqual(grab(2, 2.9), ["top", "wall", 2, 2, 3]);
  assert.deepEqual(grab(2, 3.1), ["below", "wall", 0, 2, 3]);
  // From outside, the nearest wall; near an end of a wall, its corner.
  assert.deepEqual(grab(-0.15, 1.5), ["top", "wall", 3, 0, 1.5]);
  assert.deepEqual(grab(3.8, 0.1), ["top", "corner", 1, 4, 0]);
  assert.deepEqual(grab(4.1, 6.1), ["below", "corner", 2, 4, 6]);
  // The middle of a room grabs nothing.
  assert.equal(grab(2, 1.5), null);
});
