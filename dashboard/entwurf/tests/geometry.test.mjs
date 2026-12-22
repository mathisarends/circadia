import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const FILES = [
  "core/helpers",
  "home/home",
  "home/cells",
  "home/room-geometry",
  "home/reshaping",
  "home/doors",
  "home/docking",
];
const PUBLIC = [
  "rooms",
  "doors",
  "createReshaper",
  "rectanglesOf",
  "wallsOf",
  "roomsOverlap",
  "nearestFreePlace",
  "keepInside",
  "areaOf",
  "outlineOf",
  "contains",
  "rememberDoors",
  "letDoorsFollow",
  "doorSpots",
  "roomsBeside",
  "doorsOf",
  "giveMissingDoors",
  "nearestDoorPlace",
  "sharesLine",
  "doorLine",
  "positionAlongWall",
  "entrance",
  "hall",
];
const source = FILES.map((file) => readFileSync(new URL(`../js/${file}.js`, import.meta.url), "utf8")).join(
  "\n",
);
const browser = {
  document: { getElementById: () => null, documentElement: null },
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  matchMedia: () => ({ matches: false }),
};

function sampleHome() {
  const home = new Function(...Object.keys(browser), `${source}\nreturn { ${PUBLIC.join(", ")} };`)(
    ...Object.values(browser),
  );
  const add = (id, x, z, width, depth) =>
    home.rooms.push({
      id,
      name: id,
      type: id,
      x,
      z,
      width,
      depth,
      shape: null,
      lamps: [],
      sensors: [],
      wantsDoor: false,
    });
  add("arbeitszimmer", 0, 5, 3.1, 3.6);
  add("flur", 0, 3.6, 5.3, 1.4);
  add("schlafzimmer", 0, 0, 3.9, 3.6);
  home.doors.push(
    { id: "haustuer", x: 5.3, z: 4.3, horizontal: false, width: 0.9 },
    { id: "eins", x: 1.55, z: 5, horizontal: true, width: 0.9 },
    { id: "zwei", x: 1.95, z: 3.6, horizontal: true, width: 0.9 },
  );
  const [office, corridor, bedroom] = home.rooms;
  return { ...home, office, corridor, bedroom };
}

const wallFacing = (home, room, nx, nz) =>
  home.wallsOf(room).find((wall) => wall.nx === nx && wall.nz === nz).index;
const cornerAt = (home, room, x, z) =>
  home.outlineOf(room).findIndex((corner) => corner[0] === x && corner[1] === z);

function assertHomeIsSound(home, context) {
  home.rooms.forEach((room, index) => {
    for (const other of home.rooms.slice(index + 1))
      assert(!home.roomsOverlap(room, other), `${context}: Überschneidung`);
    for (const part of home.rectanglesOf(room))
      assert(part.width > 0.899 && part.depth > 0.899, `${context}: zu schmal`);
  });
  for (const door of home.doors) {
    const spots = home.doorSpots(home.doors.filter((other) => other !== door));
    const at = home.positionAlongWall(door);
    const fits = spots.some(
      (spot) =>
        home.sharesLine(spot, home.doorLine(door)) &&
        at - door.width / 2 >= spot.from - 0.002 &&
        at + door.width / 2 <= spot.to + 0.002,
    );
    assert(fits, `${context}: Tür ${door.id} passt nicht ${JSON.stringify(door)}`);
  }
}

test("der Flur fließt als L um das Arbeitszimmer und wieder zurück", () => {
  const home = sampleHome();
  const { corridor } = home;
  Object.assign(
    corridor,
    home.createReshaper(corridor, { index: wallFacing(home, corridor, 0, -1) })(4, 8.5),
  );
  assert.equal(corridor.shape.length, 6);
  assert(Math.abs(home.areaOf(corridor.shape) - (5.3 * 1.4 + 2.2 * 3.6)) < 0.01);
  assertHomeIsSound(home, "L");
  const lowWall = home.wallsOf(corridor).find((wall) => wall.nz === -1 && wall.line > 8).index;
  Object.assign(corridor, home.createReshaper(corridor, { index: lowWall })(4, 5.02));
  assert.equal(corridor.shape, null);
  assert.equal(corridor.depth, 1.4);
});

test("eine Ecke nach innen schneidet ein L, die innere Ecke ändert es", () => {
  const home = sampleHome();
  const { bedroom } = home;
  Object.assign(
    bedroom,
    home.createReshaper(bedroom, { index: cornerAt(home, bedroom, 3.9, 0), isCorner: true })(2.4, 1.3),
  );
  assert.equal(bedroom.shape.length, 6);
  assert(home.contains(bedroom, ...home.keepInside(bedroom, 3.5, 0.5, 0.22)));
  const inner = { index: cornerAt(home, bedroom, 2.4, 1.3), isCorner: true };
  const wider = home.createReshaper(bedroom, inner)(1.5, 2);
  assert(wider.shape.some(([x, z]) => x === 1.5 && z === 2));
  const closed = home.createReshaper(bedroom, inner)(3.95, 0.02);
  assert(closed === null || closed.shape === null);
});

test("Wände und Ecken gehen nach außen, aber nicht zu klein und nicht durch Nachbarn", () => {
  const home = sampleHome();
  const { bedroom } = home;
  const rightWall = { index: wallFacing(home, bedroom, -1, 0) };
  assert.equal(home.createReshaper(bedroom, rightWall)(4.8, 1).width, 4.8);
  assert.equal(home.createReshaper(bedroom, rightWall)(0.4, 1), null);
  assert.equal(home.createReshaper(bedroom, { index: wallFacing(home, bedroom, 0, -1) })(1, 7).depth, 3.6);
  const outward = home.createReshaper(bedroom, { index: cornerAt(home, bedroom, 3.9, 0), isCorner: true })(
    4.6,
    -0.8,
  );
  assert.deepEqual([outward.width, outward.z, outward.depth], [4.6, -0.8, 4.4]);
});

test("Türen rasten an der nächsten Wand ein und lassen einander Platz", () => {
  const home = sampleHome();
  const spots = home.doorSpots(home.doors.filter((door) => door.id !== "eins"));
  const nearMiddle = home.nearestDoorPlace(spots, { x: 1.6, z: 5.3 }, { snaps: true });
  assert.deepEqual([nearMiddle.x, nearMiddle.z], [1.55, 5]);
  const besideOther = home.nearestDoorPlace(spots, { x: 1.95, z: 3.6 }, { snaps: true });
  assert(Math.abs(besideOther.x - 1.95) >= 0.99, JSON.stringify(besideOther));
});

test("eine Tür folgt ihrem Raum, und jeder Raum ohne Tür bekommt eine, wenn er sie braucht", () => {
  const home = sampleHome();
  const { bedroom, corridor } = home;
  const remembered = home.rememberDoors();
  bedroom.x = 1;
  home.letDoorsFollow(remembered, bedroom, 1, 0);
  assert.equal(home.doors.find((door) => door.id === "zwei").x, 2.95);
  bedroom.x = 20;
  home.letDoorsFollow(remembered, bedroom, 20, 0);
  assert.equal(home.doorsOf(bedroom).length, 0);
  bedroom.x = 0;
  bedroom.wantsDoor = true;
  home.giveMissingDoors();
  assert.deepEqual(home.roomsBeside(home.doorsOf(bedroom)[0]).includes(corridor), true);
});

test("3200 zufällige Umbauten bleiben ohne Überschneidung, und jede Tür passt", () => {
  for (let seed = 1; seed <= 400; seed++) {
    let state = seed;
    const random = () => (state = (state * 16807) % 2147483647) / 2147483647;
    const home = sampleHome();
    for (let step = 0; step < 8; step++) {
      const context = `Zufall ${seed}/${step}`;
      const room = home.rooms[Math.floor(random() * 3)];
      const doorsBefore = home.rememberDoors();
      const grip = { index: Math.floor(random() * home.outlineOf(room).length), isCorner: random() > 0.5 };
      const floor = home.createReshaper(room, grip)(random() * 10 - 2, random() * 12 - 2);
      if (floor) Object.assign(room, floor);
      home.letDoorsFollow(doorsBefore, room, 0, 0);
      assertHomeIsSound(home, `${context} umformen`);

      const moved = home.rooms[(step + 1) % 3];
      const before = { x: moved.x, z: moved.z, doors: home.rememberDoors() };
      Object.assign(
        moved,
        home.nearestFreePlace(moved, moved.x + random() * 4 - 2, moved.z + random() * 4 - 2),
      );
      home.letDoorsFollow(before.doors, moved, moved.x - before.x, moved.z - before.z);
      assertHomeIsSound(home, `${context} verschieben`);
      if (random() > 0.5) for (const each of home.rooms) each.wantsDoor = true;
      home.giveMissingDoors();
      assertHomeIsSound(home, `${context} ergänzen`);
    }
  }
});
