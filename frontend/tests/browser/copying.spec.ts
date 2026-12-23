import { roomsAreApart, isSoundPlan } from "../support/plan-checks";
import { DESKTOP, expect, test } from "./home-page";

test.use(DESKTOP);

test("rooms are copied to the mouse, again and again", async ({ home }) => {
  await home.hover(await home.floor(1.2, 1.2), 80);
  await home.key("Control+c");
  await home.hover(await home.floor(6.6, 1.4), 80);
  await home.key("Control+v");
  await home.settle();
  const { rooms, ...plan } = await home.state();
  const [, , bedroom, copy] = rooms;
  expect(copy).toMatchObject({ name: "Schlafzimmer 2", width: 3.9, lamps: [], x: 3.9, z: 0 });
  expect(copy.applied.abend.brightness).toBe(bedroom.applied.abend.brightness);
  expect(isSoundPlan({ rooms, ...plan })).toBe(true);

  await home.key("Control+v");
  await home.key("Control+v");
  await home.settle();
  expect((await home.state()).rooms).toHaveLength(6);
  expect(isSoundPlan(await home.state())).toBe(true);

  for (let step = 0; step < 3; step++) await home.key("Control+z");
  const restored = await home.state();
  expect([restored.rooms.length, restored.doors.length]).toEqual([3, 3]);
});

test("a room can be copied from inside, and a room without lamps works like any other", async ({ home }) => {
  await home.enter("arbeitszimmer");
  await home.key("Control+c");
  await home.key("Control+v");
  await home.settle();
  const copied = await home.state();
  const copy = copied.rooms[3];
  expect(copied.isAtHome).toBe(true);
  expect(copy.name).toBe("Arbeitszimmer 2");
  expect(roomsAreApart(copied)).toBe(true);

  await home.showTime(780);
  await home.drag(home.phase(2, "point"), [0, -25]);
  for (const { draft } of (await home.state()).rooms) expect(draft.abend.brightness).toBeGreaterThan(0);

  await home.press(await home.floor(copy.x + copy.width / 2 - 0.6, copy.z + copy.depth / 2));
  await home.settle();
  expect(await home.state()).toMatchObject({ isAtHome: false, shownRoomId: copy.id });
});
