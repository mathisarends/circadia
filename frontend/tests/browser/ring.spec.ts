import { DESKTOP, expect, test, type HomePage } from "./home-page";

test.use(DESKTOP);

const heightOf = (value: number) => 54 - 1.08 * value;
const widthOf = (value: number) => Math.sqrt(62 ** 2 - heightOf(value) ** 2);

const shownLight = async (home: HomePage, roomIndex: number) => {
  const { rooms, shownPhaseId } = await home.state();
  return rooms[roomIndex].draft[shownPhaseId];
};

test("the ring changes brightness on the left and warmth on the right", async ({ home }) => {
  await home.enter("schlafzimmer");
  const base = await shownLight(home, 2);
  const ownLight = async () => (await shownLight(home, 2)).lamps!.b3;
  const [x, y] = await home.middleOf(home.mark("b3", ".lamp"));

  await home.hover([x, y], 300);
  await expect(home.mark("b3", "circadia-light-ring")).toHaveAttribute("open");
  await home.drag([x - widthOf(base.brightness), y + heightOf(base.brightness)], [0, -43]);
  const brighter = await ownLight();
  expect(Math.abs(brighter.brightness - base.brightness - 40)).toBeLessThanOrEqual(2);
  expect(brighter.warmth).toBe(base.warmth);

  await home.hover([x, y], 300);
  await home.drag([x + widthOf(brighter.warmth), y + heightOf(brighter.warmth)], [0, 54]);
  const cooler = await ownLight();
  expect(Math.abs(brighter.warmth - cooler.warmth - 50)).toBeLessThanOrEqual(2);
  expect(cooler.brightness).toBe(brighter.brightness);

  await home.hover([x, y], 300);
  await home.press([x - 62, y]);
  expect(Math.abs((await ownLight()).brightness - 50)).toBeLessThanOrEqual(2);
  await home.undo();
  expect((await ownLight()).brightness).toBe(cooler.brightness);
  expect(Object.keys((await shownLight(home, 2)).lamps!)).toEqual(["b3"]);
});

test("a chosen lamp is moved, and the course below only changes this lamp", async ({ home }) => {
  await home.enter("schlafzimmer");
  const before = await home.device("b3");
  await home.drag(home.mark("b3", ".lamp"), [-80, 60]);
  const after = await home.device("b3");
  expect(Math.hypot(before.x - after.x, before.z - after.z)).toBeGreaterThan(0.2);

  await home.press(home.mark("b3", ".lamp"));
  await home.hover(home.phase(3, "point"), 400);
  await home.drag(home.phase(3, "point"), [0, -30]);
  expect(Object.keys((await home.room("schlafzimmer")).draft.nacht.lamps!)).toEqual(["b3"]);
});

test("the ring also works in the overview", async ({ home }) => {
  const [x, y] = await home.middleOf(home.mark("a3", ".lamp"));
  const { brightness } = await shownLight(home, 0);

  await home.hover([x, y], 300);
  await home.drag([x - 48.5, y], [0, -20]);

  expect((await shownLight(home, 0)).lamps!.a3.brightness).toBeGreaterThan(brightness);
});
