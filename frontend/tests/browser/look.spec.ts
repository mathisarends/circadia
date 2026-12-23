import { DESKTOP, expect, test } from "./home-page";

test.use({ ...DESKTOP, viewport: { width: 1920, height: 1080 } });

test("the header only names the room, and the picture stays smooth", async ({ home }) => {
  await expect(home.page.getByRole("heading")).toHaveCount(0);
  await home.enter("flur");
  await expect(home.page.getByRole("heading")).toHaveText("Flur");
  await home.leave();
  await home.showTime(780);

  const framesPerSecond = await home.page.evaluate(
    () =>
      new Promise<number>((done) => {
        const startedAt = performance.now();
        let frames = 0;
        const count = () => {
          frames++;
          const seconds = (performance.now() - startedAt) / 1000;
          if (seconds < 1.5) requestAnimationFrame(count);
          else done(frames / seconds);
        };
        count();
      }),
  );
  expect(framesPerSecond).toBeGreaterThan(40);
});
