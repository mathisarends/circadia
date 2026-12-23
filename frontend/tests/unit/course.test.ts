import { describe, expect, it } from "vitest";
import { minutesIntoStrip } from "../../src/core/clock";
import { spreadOut } from "../../src/day/strip-layout";
import { StripScale } from "../../src/day/strip-scale";
import { SAMPLE_HOME } from "../../src/home/sample-home";
import { averageLight, courseLight, lightIn, phaseIndexAt } from "../../src/light/course";

const { phases, rooms } = SAMPLE_HOME;
const [, corridor] = rooms;

describe("the light course", () => {
  const lightAt = (time: number) => courseLight(phases, (id) => corridor.applied[id], time);

  it("holds the light of a phase once it has faded in", () => {
    expect(lightAt(600)).toEqual({ brightness: 85, warmth: 20 });
    expect(lightAt(1109)).toEqual({ brightness: 85, warmth: 20 });
  });

  it("is halfway between two phases in the middle of the fade", () => {
    expect(lightAt(570)).toEqual({ brightness: 60, warmth: 41.5 });
  });

  it("keeps the last phase over midnight until the first one begins", () => {
    expect(phases[phaseIndexAt(phases, 60)].id).toBe("nacht");
    expect(lightAt(60)).toEqual({ brightness: 10, warmth: 87 });
  });
});

describe("the light of a room", () => {
  it("averages its lamps when one has its own light", () => {
    const [first] = corridor.lamps;
    const light = { brightness: 20, warmth: 40, lamps: { [first.id]: { brightness: 60, warmth: 80 } } };
    const room = { ...corridor, draft: corridor.applied, isLit: false, lastMotionAt: 0, visits: [] };

    expect(lightIn(light, room, first)).toEqual({ brightness: 60, warmth: 80 });
    expect(lightIn(light, room)).toEqual(averageLight([light, light.lamps[first.id]]));
  });
});

describe("the strip", () => {
  const scale = new StripScale(1000, 156);

  it("finds the time below a point and the point for a time", () => {
    for (const time of [240, 700, 1300, 100])
      expect(minutesIntoStrip(scale.timeAtX(scale.xOfTime(time)))).toBeCloseTo(minutesIntoStrip(time));
  });

  it("moves labels apart and keeps them inside", () => {
    const [first, second, third] = spreadOut([10, 20, 990], [50, 50, 50], 1000);

    expect(first).toBeGreaterThanOrEqual(25);
    expect(second - first).toBeCloseTo(50, 1);
    expect(third).toBe(975);
  });
});
