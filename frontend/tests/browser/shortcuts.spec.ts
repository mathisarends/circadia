import { isSoundPlan } from "../support/plan-checks";
import { DESKTOP, expect, test } from "./home-page";

test.use(DESKTOP);

test("a label renames and removes its room", async ({ home }) => {
  await home.press(home.label("Arbeitszimmer"));
  await home.type("Büro");
  expect(await home.roomNames()).toEqual(["Büro", "Flur", "Schlafzimmer"]);

  await home.press(home.label("Schlafzimmer"));
  await home.press(home.button("Raum entfernen"));
  await home.settle();
  const removed = await home.state();
  expect(removed.rooms.map(({ name }) => name)).toEqual(["Büro", "Flur"]);
  expect(removed.spare.map(({ id }) => id)).toEqual(["n2"]);
  await home.undo();
  expect((await home.room("schlafzimmer")).lamps).toHaveLength(4);
  expect((await home.state()).waitingRooms).toEqual([]);
});

test("Delete removes what is under the mouse", async ({ home }) => {
  const counts = async () => {
    const { rooms, spare, phases } = await home.state();
    return { rooms: rooms.length, spare: spare.length, phases: phases.length };
  };
  const untouched = { rooms: 3, spare: 2, phases: 4 };

  await home.hover(await home.floor(1.2, 1), 80);
  await home.key("Delete");
  expect(await counts()).toEqual({ ...untouched, rooms: 2, spare: 1 });
  await home.key("Control+z");
  await home.settle();
  for (const id of ["b2", "s3"]) {
    await home.hover(home.mark(id, id === "b2" ? ".lamp" : ".mark"), 300);
    await home.key("Delete");
    expect(await counts()).toEqual({ ...untouched, spare: 3 });
    expect(await home.roomIdOf(id)).toBeUndefined();
    await home.key("Control+z");
  }
  await home.hover(home.phase(1, "point"), 400);
  await home.key("Delete");
  expect(await counts()).toEqual({ ...untouched, phases: 3 });
  await home.key("Control+z");
  await home.hover(home.phaseTime(2), 400);
  await home.key("Delete");
  expect(await counts()).toEqual(untouched);
});

test("F2 renames, N adds, and Z needs Ctrl", async ({ home }) => {
  await home.hover(await home.floor(1.2, 1), 80);
  await home.key("F2");
  await home.type("Schlafen");
  await home.hover(await home.floor(6.8, 1.6), 80);
  await home.key("n");
  await home.type("Bad");
  await home.settle();
  await home.key("z");

  expect(await home.roomNames()).toEqual(["Arbeitszimmer", "Flur", "Schlafen", "Bad"]);
  expect(isSoundPlan(await home.state())).toBe(true);
});

test("inside a room the pen renames, the bin removes, and the last room stays", async ({ home }) => {
  await home.enter("arbeitszimmer");
  await home.press(home.button("Raum umbenennen"));
  await home.type("Studio");
  expect((await home.roomNames())[0]).toBe("Studio");

  await home.press(home.button("Raum umbenennen"));
  await home.press(home.button("Raum entfernen"));
  await home.settle();
  expect(await home.roomNames()).toEqual(["Flur", "Schlafzimmer"]);
  expect(await home.state()).toMatchObject({ isAtHome: true, occupiedRoomId: "flur" });

  await home.app.evaluate(({ studio }) => {
    for (let round = 0; round < 3; round++) studio.arranging.removeRoom(studio.home.rooms.at(-1)!);
  });
  expect((await home.state()).rooms).toHaveLength(1);
});

test("a removed room waits in the tray with its light and its devices", async ({ home }) => {
  const before = await home.room("schlafzimmer");
  await home.hover(await home.floor(1.2, 1), 80);
  await home.key("Delete");
  await home.settle();

  await home.press(home.button("Schlafzimmer hinzufügen"));
  await home.settle();

  const { rooms, waitingRooms, spare } = await home.state();
  const bedroom = rooms.find(({ id }) => id === "schlafzimmer")!;
  expect(bedroom).toMatchObject({ name: "Schlafzimmer", applied: before.applied, lamps: [] });
  expect(waitingRooms).toEqual([]);
  expect(spare.map(({ id }) => id).sort()).toEqual(["b1", "b2", "b3", "b4", "n1", "n2"]);
});
