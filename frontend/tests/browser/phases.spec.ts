import { SUN } from "../../src/core/clock";
import { DESKTOP, expect, test, type HomePage } from "./home-page";

test.use(DESKTOP);

const widthBetween = async (home: HomePage, fromTime: number, toTime: number) => {
  const width = (await home.page.locator("circadia-course").boundingBox())!.width - 48;
  return ((toTime - fromTime) / 1440) * width;
};

const phaseNames = async (home: HomePage) => (await home.state()).phases.map(({ name }) => name);

test("points, edges and times change the course", async ({ home }) => {
  const before = await home.state();
  await home.hover(home.phase(2, "point"), 500);
  await home.drag(home.phase(2, "point"), [0, -40]);
  const brighter = await home.state();
  brighter.rooms.forEach(({ draft }, index) => {
    const { abend } = before.rooms[index].draft;
    expect(draft.abend.brightness).toBeGreaterThan(abend.brightness);
    expect(draft.abend.warmth).toBe(abend.warmth);
  });
  await home.undo();
  expect((await home.state()).rooms.map(({ draft }) => draft)).toEqual(
    before.rooms.map(({ draft }) => draft),
  );

  await home.drag(home.phase(2, "edge"), [90, 0]);
  const wider = (await home.state()).phases[2];
  expect(wider.start).toBeGreaterThan(before.phases[2].start);
  expect(wider.fade).toBe(before.phases[2].fade);

  await home.drag(home.phase(2, "fade-end"), [45, 0]);
  const slower = (await home.state()).phases[2];
  expect(slower.start).toBe(wider.start);
  expect(slower.fade).toBeGreaterThan(wider.fade);

  await home.drag(home.phaseTime(2), [(await widthBetween(home, slower.start, SUN.set)) + 3, 0]);
  expect((await home.state()).phases[2].sun).toBe("set");
});

test("a phase is split, warmed, renamed, pushed away and removed", async ({ home }) => {
  const course = (await home.page.locator("circadia-course").boundingBox())!;
  await home.press([course.x + 24 + (await widthBetween(home, 240, 735)), course.y + 80]);
  expect(Math.abs((await home.state()).shownTime - 735)).toBeLessThan(3);

  await home.press(home.page.locator(".split"));
  const split = await home.state();
  const noonId = split.phases[2].id;
  expect(split.phases).toHaveLength(5);
  expect(split.phases[2]).toMatchObject({ name: "Mittag", start: 735 });
  expect(split.rooms[1].draft[noonId]).toEqual(split.rooms[1].draft.tag);

  const [ringX, ringY] = await home.middleOf(home.phaseRing(2));
  await home.drag([ringX + 62, ringY + 30], [0, -60]);
  const { draft } = await home.room("flur");
  expect(draft[noonId].warmth).toBeGreaterThan(draft.tag.warmth);
  expect(draft[noonId].brightness).toBe(draft.tag.brightness);

  await home.press(home.phaseName(2));
  await home.type("Kochen");
  expect((await phaseNames(home))[2]).toBe("Kochen");

  await home.closeRing();
  const { phases } = await home.state();
  await home.drag(home.phase(3, "edge"), [
    (await widthBetween(home, phases[3].start, phases[2].start)) + 6,
    0,
  ]);
  expect(await phaseNames(home)).not.toContain("Kochen");
  await home.undo();
  expect(await phaseNames(home)).toContain("Kochen");

  await home.hover([720, 300], 300);
  if ((await home.state()).openPhaseId !== noonId) await home.press(home.phase(2, "point"));
  await home.press(home.button("Abschnitt entfernen"));
  expect((await home.state()).phases).toHaveLength(4);
  await home.undo();

  await home.press(home.button("Übernehmen"));
  expect((await home.state()).hasUnappliedChanges).toBe(false);
  await home.load();
  expect((await phaseNames(home))[2]).toBe("Kochen");
});

test("there are at most eight phases, and their times never overlap", async ({ home }) => {
  await home.app.evaluate(({ studio }) => {
    for (const time of [735, 330, 480, 850, 1250]) {
      studio.player.showTime(time);
      studio.phaseEditor.split();
    }
  });
  await home.hover([720, 300], 300);
  expect((await home.state()).phases).toHaveLength(8);
  await home.showTime(1020);
  await expect(home.page.locator(".split")).toHaveCount(0);

  const times = await home.page.locator("circadia-time-row .time").all();
  const boxes = await Promise.all(times.map(async (time) => (await time.boundingBox())!));
  boxes.slice(1).forEach((box, index) => {
    const before = boxes[index];
    expect(before.x + before.width).toBeLessThanOrEqual(box.x + 1);
  });

  await home.press(home.button("Den Tag abspielen"));
  expect((await home.state()).isPlaying).toBe(true);
});
