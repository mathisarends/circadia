import { doorsOf, roomsBeside } from "../../src/home/doors";
import { isSoundPlan, misfitDoors } from "../support/plan-checks";
import { DESKTOP, expect, test, type HomePage } from "./home-page";

const OFFICE_DOOR = "tuer-arbeitszimmer";
const BEDROOM_DOOR = "tuer-schlafzimmer";
const FRONT_DOOR = "haustuer";

test.use(DESKTOP);

async function roomIdsBeside(home: HomePage, doorId: string) {
  const { rooms, doors } = await home.state();
  const door = doors.find(({ id }) => id === doorId)!;
  return roomsBeside(rooms, door)
    .map(({ id }) => id)
    .sort();
}

test("a door is moved along its wall and to an outer wall", async ({ home }) => {
  await home.hover(await home.floor(1.6, 6.4));
  await expect(home.mark(OFFICE_DOOR)).toContainClass("near");

  const onDoor = await home.floor(1.2, 5);
  await home.dragTo(onDoor, await home.floor(0.35, 5));
  const moved = await home.door(OFFICE_DOOR);
  expect(moved.z).toBe(5);
  expect(moved.x).toBeCloseTo(0.7, 1);
  expect(await roomIdsBeside(home, OFFICE_DOOR)).toEqual(["arbeitszimmer", "flur"]);
  await home.undo();
  expect((await home.door(OFFICE_DOOR)).x).toBe(1.55);

  await home.dragTo(onDoor, await home.floor(3.1, 7));
  const outside = await home.door(OFFICE_DOOR);
  expect(outside).toMatchObject({ x: 3.1, horizontal: false });
  expect(Math.abs(outside.z - 7)).toBeLessThan(0.4);
  expect(await roomIdsBeside(home, OFFICE_DOOR)).toEqual(["arbeitszimmer"]);
  expect((await home.state()).hallId).toBe("flur");
  expect(misfitDoors(await home.state())).toEqual([]);

  await home.load();
  expect((await home.door(OFFICE_DOOR)).x).toBe(3.1);
});

test("the front door moves, its sensor makes room and visitors use it", async ({ home }) => {
  await home.dragTo(home.mark(FRONT_DOOR, ".bar"), await home.floor(4.5, 3.6));
  const door = await home.door(FRONT_DOOR);
  expect(door).toMatchObject({ z: 3.6, horizontal: true });
  expect((await home.state()).hallId).toBe("flur");
  const { x, z } = await home.device("s2");
  expect(Math.abs(x - door.x) > door.width / 2 || Math.abs(z - door.z) > 0.2).toBe(true);

  await home.app.evaluate(({ studio }) => studio.simulation.visit());
  await home.page.waitForTimeout(3000);
  expect((await home.room("flur")).visits.at(-1)!.secondsLate).toBeLessThan(2);
});

test("a door removed by hand stays away until it is brought back", async ({ home }) => {
  await home.hover(home.mark(BEDROOM_DOOR, ".bar"));
  await home.key("Delete");
  const removed = await home.state();
  expect([removed.doors.length, removed.rooms.length]).toEqual([2, 3]);

  await home.dragTo(await home.floor(1.2, 1), await home.floor(1.9, 1));
  const moved = await home.state();
  expect(doorsOf(moved, moved.rooms[2])).toEqual([]);
  await home.key("Control+z");
  await home.key("Control+z");
  await home.settle();
  expect(await roomIdsBeside(home, BEDROOM_DOOR)).toEqual(["flur", "schlafzimmer"]);

  await home.press(home.mark(BEDROOM_DOOR, ".bar"));
  const { x } = await home.door(BEDROOM_DOOR);
  await home.key("ArrowRight");
  expect(Math.abs((await home.door(BEDROOM_DOOR)).x - x)).toBeCloseTo(0.1);
  await home.press(home.mark(BEDROOM_DOOR, ".bin"));
  expect((await home.state()).doors).toHaveLength(2);
});

test("new doors come from the tray and from the keyboard", async ({ home }) => {
  const pill = home.button("Tür hinzufügen");
  await home.dragTo(pill, await home.floor(0, 6.5));
  const added = (await home.state()).doors[3];
  expect(added.x).toBe(0);
  expect(Math.abs(added.z - 6.5)).toBeLessThan(0.3);
  await home.dragTo(home.mark(added.id, ".bar"), home.tray);
  expect((await home.state()).doors).toHaveLength(3);

  await home.press(pill);
  const withFourth = await home.state();
  expect(withFourth.doors).toHaveLength(4);
  expect(isSoundPlan(withFourth)).toBe(true);
  await expect(home.mark(withFourth.doors[3].id, ".bar")).toBeFocused();
  await home.key("Control+z");

  await home.hover(await home.floor(3.75, 1.2));
  await home.key("t");
  const byKey = (await home.state()).doors[3];
  expect(byKey.x).toBe(3.9);
  expect(Math.abs(byKey.z - 1.2)).toBeLessThan(0.2);
});

test("inside a room a door moves to another wall", async ({ home }) => {
  await home.enter("schlafzimmer");
  await home.dragTo(home.mark(BEDROOM_DOOR, ".bar"), await home.floor(0, 1.9));

  expect(await home.door(BEDROOM_DOOR)).toMatchObject({ x: 0, horizontal: false });
  expect(isSoundPlan(await home.state())).toBe(true);
});
