import { DESKTOP, expect, test } from "./home-page";

test.use(DESKTOP);

const VISIT_LASTS_MS = 4300;

test("a visit lights the corridor at once, without the door sensor too late", async ({ home }) => {
  const lastVisit = async () => (await home.room("flur")).visits.at(-1)!;
  await home.enter("flur");
  await home.key("b");
  await home.page.waitForTimeout(VISIT_LASTS_MS);
  expect((await lastVisit()).secondsLate).toBe(0);

  await home.key("a");
  await home.key("b");
  await home.page.waitForTimeout(VISIT_LASTS_MS);
  const late = await lastVisit();
  expect(late.secondsLate).toBeGreaterThanOrEqual(1);
  await home.showTime(late.time);
  await expect(home.page.locator("circadia-strip-bubble")).toContainText("zu spät");

  await home.press(home.page.getByRole("switch"));
  expect((await home.state()).liveRoomId).toBe("flur");
});
