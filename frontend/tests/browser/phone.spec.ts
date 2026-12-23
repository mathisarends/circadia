import type { Locator } from "@playwright/test";
import type { Sensor } from "../../src/home/types";
import { roomsAreApart } from "../support/plan-checks";
import { expect, PHONE, test, type HomePage } from "./home-page";

test.use(PHONE);

const boxesOf = async (locator: Locator) =>
  Promise.all((await locator.all()).map(async (element) => (await element.boundingBox())!));

test("everything fits on the screen", async ({ home }) => {
  expect(await home.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const pills = await boxesOf(home.tray.locator(".pill"));
  const others = [
    ...(await boxesOf(home.page.locator("circadia-room-label .label"))),
    ...(await boxesOf(home.button("Den Tag abspielen"))),
  ];

  for (const pill of pills) {
    expect(pill.x).toBeGreaterThanOrEqual(0);
    expect(pill.x + pill.width).toBeLessThanOrEqual(390);
    for (const other of others)
      expect(
        pill.x + pill.width < other.x ||
          other.x + other.width < pill.x ||
          pill.y + pill.height < other.y ||
          other.y + other.height < pill.y,
      ).toBe(true);
  }
});

async function lightOfLamp(home: HomePage) {
  const { shownPhaseId, rooms } = await home.state();
  const light = rooms[2].draft[shownPhaseId];
  return light.lamps?.b1 ?? light;
}

test("light is changed with a finger", async ({ home }) => {
  await home.press(home.mark("b1", ".lamp"));
  await home.settle();
  expect(await home.state()).toMatchObject({ isAtHome: false, chosenLampId: "b1" });

  const [x, y] = await home.middleOf(home.mark("b1", ".lamp"));
  const before = await lightOfLamp(home);
  await home.drag([x - 55, y + 28], [0, -50]);
  const brighter = await lightOfLamp(home);
  expect(brighter.brightness).toBeGreaterThan(before.brightness);
  await home.drag([x + 55, y - 28], [0, 60]);
  const cooler = await lightOfLamp(home);
  expect(cooler.warmth).toBeLessThan(brighter.warmth);
  expect(cooler.brightness).toBe(brighter.brightness);

  await home.closeRing();
  await home.press(home.phase(1, "point"));
  expect((await home.state()).openPhaseId).toBe("tag");
  const { warmth } = (await home.room("schlafzimmer")).draft.tag;
  const [ringX, ringY] = await home.middleOf(home.phaseRing(1));
  await home.drag([ringX + 62, ringY], [0, -30]);
  expect((await home.room("schlafzimmer")).draft.tag.warmth).toBeGreaterThan(warmth);

  const apply = (await home.button("Übernehmen").boundingBox())!;
  const live = (await home.page.locator(".live").boundingBox())!;
  expect(apply.x + apply.width).toBeLessThanOrEqual(390);
  expect(apply.y).toBeGreaterThanOrEqual(live.y + live.height);
});

test("phases are split and moved with a finger", async ({ home }) => {
  await home.showTime(850);
  await home.press(home.page.locator(".split"));
  const { phases } = await home.state();
  expect(phases).toHaveLength(5);

  await home.closeRing();
  await home.drag(home.phaseTime(4), [-14, 0]);
  expect((await home.state()).phases[4].start).toBeLessThan(phases[4].start);
});

test("rooms and sensors are moved with a finger", async ({ home }) => {
  await home.dragTo(await home.floor(1.2, 1), await home.floor(2.4, 1));
  const moved = await home.state();
  expect(moved.rooms[2].x).toBeGreaterThan(0.5);
  expect(roomsAreApart(moved)).toBe(true);
  await home.undo();

  const mark = home.mark("s1");
  const [x, y] = await home.middleOf(mark);
  const { y: height } = await home.device<Sensor>("s1");
  await home.drag(mark, [-6, 40], async () => {
    const [nowX, nowY] = await home.middleOf(mark);
    expect(Math.hypot(nowX - x + 6, nowY - y - 40)).toBeLessThanOrEqual(4);
  });
  expect(Math.abs((await home.device<Sensor>("s1")).y - height)).toBeGreaterThan(0.1);
});

test("a tap renames a room, a corner is pulled and the floor opens the room", async ({ home }) => {
  await home.press(home.label("Flur"));
  await expect(home.page.getByRole("textbox", { name: "Name" })).toBeFocused();
  await expect(home.button("Raum entfernen")).toBeInViewport({ ratio: 1 });
  await home.key("Escape");

  await home.dragTo(await home.floor(3.9, 0), await home.floor(2.3, 1.5));
  const cut = await home.state();
  expect(cut.rooms[2].shape).toHaveLength(6);
  expect(roomsAreApart(cut)).toBe(true);

  await home.press(await home.floor(1.2, 7.8));
  await home.settle();
  expect(await home.state()).toMatchObject({ isAtHome: false, shownRoomId: "arbeitszimmer" });
});
