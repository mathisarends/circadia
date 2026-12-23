import { afterEach, describe, expect, it } from "vitest";
import { clockNow, daylightAt, setClock, setSun, sun, timeInSkyPicture } from "../../src/core/clock";

const WINTER_SUN = { rise: 465, set: 960 };

afterEach(() => setSun(WINTER_SUN));

describe("the sky", () => {
  it("follows the sun of the home", () => {
    setSun({ rise: 290, set: 1290 });

    expect(timeInSkyPicture(290)).toBe(WINTER_SUN.rise);
    expect(timeInSkyPicture(1290)).toBe(WINTER_SUN.set);
    expect(timeInSkyPicture(1440)).toBe(1440);
    expect(daylightAt(1200)).toBeGreaterThan(daylightAt(1290));
  });

  it("keeps its usual picture when the home has no location", () => {
    setSun({ rise: 290, set: 1290 });
    setSun(null);

    expect(sun).toEqual({ ...WINTER_SUN, isKnown: false });
  });
});

it("the clock runs on from the time of the home", () => {
  setClock(1000);

  expect(clockNow()).toBeGreaterThanOrEqual(1000);
});
