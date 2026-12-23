import { roomsBeside } from "../../src/home/doors";
import { isSoundPlan } from "../support/plan-checks";
import { expect, PHONE, test } from "./home-page";

const BEDROOM_DOOR = "tuer-schlafzimmer";

test.use(PHONE);

test("doors are moved, removed and added with a finger", async ({ home }) => {
  const start = await home.floor(1.95, 3.6);
  const goal = await home.floor(3.2, 3.6);
  await home.drag(home.mark(BEDROOM_DOOR, ".bar"), [goal[0] - start[0], goal[1] - start[1]]);
  const moved = await home.door(BEDROOM_DOOR);
  expect(moved.z).toBe(3.6);
  expect(Math.abs(moved.x - 3.2)).toBeLessThan(0.15);

  await home.press(home.mark(BEDROOM_DOOR, ".bar"));
  const bin = home.mark(BEDROOM_DOOR, ".bin");
  await expect(bin).toBeInViewport({ ratio: 1 });
  await home.press(bin);
  expect((await home.state()).doors).toHaveLength(2);

  await home.enter("arbeitszimmer");
  await home.press(home.button("Tür hinzufügen"));
  const plan = await home.state();
  expect(plan.doors).toHaveLength(3);
  expect(roomsBeside(plan.rooms, plan.doors[2])).toContain(plan.rooms[0]);
  expect(isSoundPlan(plan)).toBe(true);
});
