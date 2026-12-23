import { contains } from "../../src/home/room-geometry";
import { lensOf } from "../../src/home/sensor-view";
import type { Sensor } from "../../src/home/types";
import { DESKTOP, expect, test, type HomePage } from "./home-page";

test.use(DESKTOP);

const drawnField = (home: HomePage, id: string) =>
  home.app.evaluate((app, sensorId) => {
    const { sensorModels } = app.shadowRoot!.querySelector("circadia-scene")!.sceneView;
    const [, model] = [...sensorModels].find(([sensor]) => sensor.id === sensorId)!;
    const numbers = [...model.field.geometry.getAttribute("position").array];
    return {
      isShown: model.field.visible,
      hasWallPiece: model.wallPiece.visible,
      points: Array.from({ length: numbers.length / 3 }, (_, index) =>
        numbers.slice(index * 3, index * 3 + 3),
      ),
    };
  }, id);

async function inspect(home: HomePage, id: string) {
  const sensor = await home.device<Sensor>(id);
  const room = await home.room((await home.roomIdOf(id))!);
  const { points, ...drawn } = await drawnField(home, id);
  const lens = lensOf(sensor);
  const floorDistances = points
    .filter(([, y]) => y < 0.05)
    .map(([x, , z]) => Math.hypot(x - lens[0], z - lens[2]));
  const [topX, topY, topZ] = points.reduce((a, b) => (b[1] > a[1] ? b : a));
  expect(Math.hypot(topX - lens[0], topY - lens[1], topZ - lens[2]), "starts at the lens").toBeLessThan(
    0.005,
  );
  expect(
    points.filter(([x, , z]) => !contains(room, x, z)),
    "stays in the room",
  ).toEqual([]);
  return {
    ...drawn,
    height: sensor.y,
    nx: sensor.nx,
    nearest: Math.min(...floorDistances),
    farthest: Math.max(...floorDistances),
  };
}

async function dragSensor(home: HomePage, goal: [number, number]) {
  const mark = home.mark("s1");
  await home.dragTo(mark, goal, async () => {
    const [x, y] = await home.middleOf(mark);
    expect(Math.hypot(x - goal[0], y - goal[1])).toBeLessThanOrEqual(4);
  });
}

test("a sensor hangs on any wall and its field starts at the lens", async ({ home }) => {
  expect(await inspect(home, "s1")).toMatchObject({ hasWallPiece: true, isShown: false });
  await home.hover(home.mark("s1"), 300);
  const start = await inspect(home, "s1");
  expect(start.isShown).toBe(true);

  const [x, y] = await home.middleOf(home.mark("s1"));
  await dragSensor(home, [x + 4, y + 45]);
  const lower = await inspect(home, "s1");
  expect(lower.height).toBeLessThan(start.height - 0.2);
  expect(lower.nearest).toBeLessThan(start.nearest - 0.1);
  expect(lower.farthest).toBeGreaterThanOrEqual(start.farthest - 0.01);

  await dragSensor(home, await home.spaceAt(0.12, 1.1, 7.4));
  const back = await inspect(home, "s1");
  expect(back).toMatchObject({ nx: 1, hasWallPiece: false });
  expect(Math.abs(back.height - 1.1)).toBeLessThan(0.06);

  await dragSensor(home, await home.spaceAt(2.98, 1.2, 6.8));
  const front = await inspect(home, "s1");
  expect(front).toMatchObject({ nx: -1, hasWallPiece: true });
  expect(Math.abs(front.height - 1.2)).toBeLessThan(0.06);

  for (let step = 0; step < 3; step++) await home.undo();
  expect((await inspect(home, "s1")).height).toBe(start.height);
});

test("the fields of the corridor sensors stay in the corridor, also when it is an L", async ({ home }) => {
  for (const id of ["s2", "s3"]) await inspect(home, id);
  await home.dragTo(await home.floor(4.2, 5), await home.floor(4.2, 8.55));
  expect((await home.room("flur")).shape).toHaveLength(6);
  for (const id of ["s2", "s3"]) await inspect(home, id);
});
