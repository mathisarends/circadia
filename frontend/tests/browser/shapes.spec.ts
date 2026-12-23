import { LAMP_HEIGHTS } from "../../src/home/measures";
import { contains, outlineOf } from "../../src/home/room-geometry";
import type { Lamp, Point } from "../../src/home/types";
import { isSoundPlan } from "../support/plan-checks";
import { DESKTOP, expect, test, type HomePage } from "./home-page";

test.use(DESKTOP);

const pullFloor = async (home: HomePage, from: Point, to: Point) =>
  home.dragTo(await home.floor(...from), await home.floor(...to));

async function expectTidyHome(home: HomePage) {
  const plan = await home.state();
  expect(isSoundPlan(plan)).toBe(true);
  for (const room of plan.rooms)
    for (const { x, z } of [...room.lamps, ...room.sensors]) expect(contains(room, x, z)).toBe(true);
}

test("the corridor flows around the office and holds a lamp in its new arm", async ({ home }) => {
  await pullFloor(home, [4.2, 5], [4.2, 8.55]);
  expect(await home.room("flur")).toMatchObject({ depth: 5 });
  expect((await home.room("flur")).shape).toHaveLength(6);
  await expectTidyHome(home);
  await home.load();
  expect((await home.room("flur")).shape).toHaveLength(6);

  const lamp = await home.device<Lamp>("f2");
  await home.dragTo(
    await home.spaceAt(lamp.x, LAMP_HEIGHTS.ceiling, lamp.z),
    await home.spaceAt(4.2, LAMP_HEIGHTS.ceiling, 7.6),
  );
  expect((await home.device("f2")).z).toBeGreaterThan(7);
});

test("a corner pulled inward cuts an L that can be copied, moved and changed", async ({ home }) => {
  await pullFloor(home, [3.9, 0], [2.4, 1.4]);
  expect((await home.room("schlafzimmer")).shape).toHaveLength(6);
  await expectTidyHome(home);

  await home.hover(await home.floor(1.2, 1), 80);
  await home.key("Control+c");
  await home.hover(await home.floor(7.5, 1.5), 80);
  await home.key("Control+v");
  await home.settle();
  const { rooms } = await home.state();
  expect(rooms[3].shape).toEqual(rooms[2].shape);
  const { x, z } = rooms[3];
  await pullFloor(home, [x + 0.6, z + 0.6], [x + 1.4, z + 2.8]);
  await expectTidyHome(home);
  await home.key("Control+z");
  await home.key("Control+z");
  await home.settle();
  expect((await home.state()).rooms).toHaveLength(3);

  await pullFloor(home, [2.4, 1.4], [1.8, 1.9]);
  const recut = outlineOf(await home.room("schlafzimmer"));
  expect(recut).toHaveLength(6);
  expect(recut.some(([cornerX]) => cornerX > 1.5 && cornerX < 2.2)).toBe(true);
  await home.undo();
  await home.undo();
  expect((await home.room("schlafzimmer")).shape).toBeNull();
});

test("a wall pulled inward makes the room smaller", async ({ home }) => {
  await pullFloor(home, [3.9, 1.6], [3, 1.6]);

  expect(Math.abs((await home.room("schlafzimmer")).width - 3)).toBeLessThan(0.11);
  await expectTidyHome(home);
});
