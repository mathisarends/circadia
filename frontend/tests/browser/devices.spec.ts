import { LAMP_HEIGHTS, LAMP_WALL_GAP } from "../../src/home/measures";
import type { Lamp, Sensor } from "../../src/home/types";
import { DESKTOP, expect, test } from "./home-page";

test.use(DESKTOP);

test("devices come from the tray, sensors move between rooms and lamps stay in theirs", async ({ home }) => {
  const firstPill = home.tray.locator(".pill").first();
  await home.press(firstPill);
  expect(await home.roomIdOf("n1")).toBe("schlafzimmer");
  await home.dragTo(firstPill, await home.spaceAt(0, 1.45, 1.8));
  expect(await home.roomIdOf("n2")).toBe("schlafzimmer");
  expect((await home.state()).spare).toEqual([]);

  const before = await home.device<Sensor>("s3");
  await home.drag(home.mark("s3"), [90, 10]);
  const after = await home.device<Sensor>("s3");
  expect(Math.hypot(after.x - before.x, after.z - before.z)).toBeGreaterThan(0.1);

  await home.dragTo(home.mark("n1", ".lamp"), home.tray);
  expect(await home.roomIdOf("n1")).toBeUndefined();
  await home.undo();
  expect(await home.roomIdOf("n1")).toBe("schlafzimmer");

  const lamp = await home.device<Lamp>("b4");
  const shade = await home.spaceAt(lamp.x, LAMP_HEIGHTS[lamp.kind], lamp.z);
  const foot = await home.floor(lamp.x, lamp.z);
  const goal = await home.floor(2.2, 7.4);
  await home.drag(shade, [goal[0] - foot[0], goal[1] - foot[1]]);
  expect(await home.roomIdOf("b4")).toBe("schlafzimmer");
  expect((await home.device<Lamp>("b4")).z).toBeCloseTo(3.6 - LAMP_WALL_GAP);
});

test("a door sensor with an empty battery is repaired, and a lamp changes its kind", async ({ home }) => {
  await home.app.evaluate(({ studio }) => studio.simulation.breakDoorSensor());
  await home.enter("flur");
  await home.press(home.button("Batterie gewechselt"));
  expect((await home.state()).doorSensorState).toBe("waiting");
  await home.app.evaluate(({ studio }) => studio.simulation.visit());
  await expect.poll(async () => (await home.state()).doorSensorState).toBe("fixed");

  await home.press(home.mark("f1", ".lamp"));
  await home.press(home.mark("f1", ".ring-button"));
  expect(await home.device("f1")).toMatchObject({ kind: "table" });
});
