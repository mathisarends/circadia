import { doorsOf } from "../../src/home/doors";
import { isSoundPlan } from "../support/plan-checks";
import { DESKTOP, expect, test, type HomePage } from "./home-page";

test.use(DESKTOP);

const cursor = (home: HomePage) =>
  home.page.locator("circadia-scene canvas").evaluate((canvas) => getComputedStyle(canvas).cursor);

test("a room is moved with its lamps and doors and never overlaps another", async ({ home }) => {
  const before = await home.room("schlafzimmer");
  const lampBefore = await home.device("b4");
  const inside = await home.floor(1.9, 1.2);
  await home.hover(inside, 80);
  expect(await cursor(home)).toBe("move");

  await home.dragTo(inside, await home.floor(3.3, 1.25));
  const moved = await home.room("schlafzimmer");
  expect(moved.x).toBeCloseTo(1.4);
  expect(moved).toMatchObject({ z: 0, width: before.width });
  expect((await home.device("b4")).x - lampBefore.x).toBeCloseTo(moved.x);
  expect((await home.door("tuer-schlafzimmer")).x).toBeCloseTo(3.35);

  await home.dragTo(await home.floor(3, 1.2), await home.floor(1.5, 7.2));
  expect(isSoundPlan(await home.state())).toBe(true);
  await home.undo();
  await home.undo();
  expect(await home.room("schlafzimmer")).toEqual(before);
});

test("a wall is pulled to make a room wider", async ({ home }) => {
  const [x, y] = await home.floor(3.9, 1.4);
  const edge: [number, number] = [x - 2, y];
  await home.hover(edge, 150);
  expect(await cursor(home)).toContain("resize");

  await home.dragTo(edge, await home.floor(4.8, 1.4));
  const wider = await home.room("schlafzimmer");
  expect(wider.width).toBeGreaterThan(4.5);
  expect(wider).toMatchObject({ x: 0, depth: 3.6 });
});

test("a new room is named, furnished, renamed, removed and brought back", async ({ home }) => {
  await home.dragTo(home.button("Raum hinzufügen"), await home.floor(4.7, 6.6));
  await home.type("Küche");
  await home.settle();
  const added = await home.state();
  const kitchen = added.rooms[3];
  expect(kitchen).toMatchObject({ name: "Küche", lamps: [] });
  expect(doorsOf(added, kitchen)).toHaveLength(1);
  expect(isSoundPlan(added)).toBe(true);

  await home.enter(kitchen.id);
  await home.press(home.tray.locator(".pill").first());
  expect(await home.roomIdOf("n2")).toBe(kitchen.id);
  await home.press(home.page.getByRole("heading"));
  await home.type("Wohnküche");
  expect((await home.roomNames())[3]).toBe("Wohnküche");
  await home.leave();

  const { x, z, width, depth } = await home.room(kitchen.id);
  await home.dragTo(await home.floor(x + width * 0.25, z + depth * 0.3), home.tray);
  const removed = await home.state();
  expect([removed.rooms.length, removed.doors.length]).toEqual([3, 3]);
  expect(removed.spare.map(({ id }) => id)).toContain("n2");
  await home.undo();
  await home.load();
  const restored = await home.state();
  expect([restored.rooms.length, restored.doors.length]).toEqual([4, 4]);
  expect(restored.rooms[3]).toMatchObject({ name: "Wohnküche", sensors: [{ id: "n2" }] });
});

test("dragging beside the home only turns the view", async ({ home }) => {
  const [before] = await home.floor(0, 0);
  await home.drag([260, 200], [120, 0]);
  const [after] = await home.floor(0, 0);

  expect(Math.abs(after - before)).toBeGreaterThan(5);
  expect((await home.state()).rooms).toHaveLength(3);
});
