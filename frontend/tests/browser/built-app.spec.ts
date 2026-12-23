import { DESKTOP, expect, test } from "./home-page";

test.use(DESKTOP);

test("the built app shows the home and opens a room", async ({ home }) => {
  await expect(home.page.locator("circadia-door-mark")).toHaveCount(3);

  await home.press(await home.floor(1.2, 7.8));
  await home.settle();

  await expect(home.page.getByRole("heading")).toHaveText("Arbeitszimmer");
});
