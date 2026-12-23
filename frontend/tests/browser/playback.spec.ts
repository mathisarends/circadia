import type { Page } from "@playwright/test";
import { DESKTOP, expect, test, type HomePage } from "./home-page";

test.use(DESKTOP);

async function setNightBrightness(home: HomePage, brightness: number) {
  await home.app.evaluate(({ studio }, level) => {
    for (const room of studio.home.rooms) room.draft.nacht = { brightness: level, warmth: 80 };
    studio.changed();
  }, brightness);
  await home.page.waitForTimeout(450);
}

async function gapToCourse(home: HomePage) {
  const buttons = (await home.page.locator("circadia-playback .pill").boundingBox())!;
  const crest = await home.app.evaluate(async (app, right) => {
    const { StripScale } = (await import(
      "/src/day/strip-scale.ts" as string
    )) as typeof import("../../src/day/strip-scale");
    const course = app
      .shadowRoot!.querySelector("circadia-day")!
      .shadowRoot!.querySelector("circadia-course")!;
    const box = course.getBoundingClientRect();
    const scale = new StripScale(box.width, box.height);
    const heights = [];
    for (const lightAt of app.studio.lights.allCourses)
      for (let x = 24; x <= right - box.left; x += 3)
        heights.push(scale.yOfBrightness(lightAt(scale.timeAtX(x)).brightness));
    return box.top + Math.min(...heights);
  }, buttons.x + buttons.width);
  return crest - buttons.y - buttons.height;
}

async function expectNoCoveredPoint(page: Page) {
  const buttons = (await page.locator("circadia-playback div").boundingBox())!;
  for (const point of await page.locator("circadia-phase-handles .point > i").all()) {
    const box = (await point.boundingBox())!;
    const isBeside = box.x >= buttons.x + buttons.width || box.x + box.width <= buttons.x;
    expect(isBeside || box.y >= buttons.y + buttons.height || box.y + box.height <= buttons.y).toBe(true);
  }
}

for (const viewport of [
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
  { width: 728, height: 660 },
  { width: 390, height: 844 },
])
  test(`the play button sits right above the course at ${viewport.width} px`, async ({ home }) => {
    await home.page.setViewportSize(viewport);
    await home.showTime(1300);
    for (const brightness of [5, 34, 100]) {
      await setNightBrightness(home, brightness);
      const gap = await gapToCourse(home);
      expect(gap).toBeGreaterThanOrEqual(9.5);
      expect(gap).toBeLessThanOrEqual(viewport.width < 800 ? 60 : 14.5);
      await expectNoCoveredPoint(home.page);
    }
    await home.button("Den Tag abspielen").click({ trial: true });
    await home.button("Jetzt").click();
    expect((await home.state()).previewTime).toBeNull();
  });

test("the day plays and stops", async ({ home }) => {
  await home.press(home.button("Den Tag abspielen"));
  expect((await home.state()).isPlaying).toBe(true);
  await home.press(home.button("Anhalten"));
  expect((await home.state()).isPlaying).toBe(false);
  await home.press(home.button("Jetzt"));
  expect((await home.state()).previewTime).toBeNull();
});

test("the buttons make room for a ring beside them", async ({ home }) => {
  await home.enter("flur");
  await home.app.evaluate(({ studio }) => {
    studio.home.phases[0].start = 270;
    studio.home.phases[1].start = 330;
    studio.changed();
  });
  const buttons = home.page.locator("circadia-playback div");

  await home.hover(home.phase(0, "point"), 400);
  await expect(buttons).toContainClass("crowded");
  await home.hover([700, 300], 500);
  await expect(buttons).not.toContainClass("crowded");
  await expectNoCoveredPoint(home.page);
});
