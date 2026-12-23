import { doorsOf, roomsBeside } from "../../src/home/doors";
import { isSoundPlan } from "../support/plan-checks";
import { DESKTOP, expect, test } from "./home-page";

const BEDROOM_DOOR = "tuer-schlafzimmer";

test.use(DESKTOP);

test("a door goes where its room goes", async ({ home }) => {
  await home.app.evaluate(({ studio }, id) => {
    studio.home.doors.find((door) => door.id === id)!.x = 0.8;
    studio.changed();
  }, BEDROOM_DOOR);
  await home.dragTo(await home.floor(1.9, 1.2), await home.floor(2.9, 1.2));
  const { x } = await home.room("schlafzimmer");
  expect((await home.door(BEDROOM_DOOR)).x - x).toBeCloseTo(0.8, 1);
  await home.undo();
  expect((await home.door(BEDROOM_DOOR)).x).toBe(0.8);

  await home.dragTo(await home.floor(3.9, 1.6), await home.floor(3, 1.6));
  expect((await home.door(BEDROOM_DOOR)).x).toBe(0.8);
  expect(isSoundPlan(await home.state())).toBe(true);

  await home.dragTo(await home.floor(1.2, 1), await home.floor(6.2, 5.6));
  const elsewhere = await home.state();
  expect(isSoundPlan(elsewhere)).toBe(true);
  for (const door of elsewhere.doors.filter(({ id }) => id === BEDROOM_DOOR))
    expect(roomsBeside(elsewhere.rooms, door)).toHaveLength(2);
  await home.undo();
  expect((await home.door(BEDROOM_DOOR)).x).toBe(0.8);
});

test("a new room gets a door and takes it along when it goes", async ({ home }) => {
  await home.hover(await home.floor(1.2, 1), 80);
  await home.key("Control+c");
  await home.hover(await home.floor(7.5, 1.5), 80);
  await home.key("Control+v");
  await home.settle();
  const copied = await home.state();
  expect(doorsOf(copied, copied.rooms[3])).toHaveLength(1);
  expect(isSoundPlan(copied)).toBe(true);

  const { x, z } = copied.rooms[3];
  await home.hover(await home.floor(x + 1, z + 1), 80);
  await home.key("Delete");
  await home.settle();
  const removed = await home.state();
  expect([removed.rooms.length, removed.doors.length]).toEqual([3, 3]);
  expect(isSoundPlan(removed)).toBe(true);
});

test("the doors stay when the corridor becomes an L", async ({ home }) => {
  await home.dragTo(await home.floor(4.2, 5), await home.floor(4.2, 8.55));

  const plan = await home.state();
  expect(plan.rooms[1].shape).toHaveLength(6);
  expect(plan.doors).toHaveLength(3);
  expect(isSoundPlan(plan)).toBe(true);
});
