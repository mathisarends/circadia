import { describe, expect, it } from "vitest";
import { contains } from "../../src/home/room-geometry";
import { SAMPLE_HOME } from "../../src/home/sample-home";
import { seenFloorStrips } from "../../src/home/sensor-view";
import { sensorPlaceOn, wallSidesOf } from "../../src/home/wall-sides";

const FLOOR = 0.035;

describe("the view of a sensor", () => {
  const { rooms, doors } = SAMPLE_HOME;
  const places = rooms.flatMap((room) =>
    wallSidesOf(room).flatMap((side) =>
      [0.2, 0.8, 1.6].flatMap((height) =>
        [0.1, 0.5, 0.9].map((share) => ({
          name: `${room.name}, wall ${side.index}, ${height} m, ${share * 100} %`,
          room,
          place: sensorPlaceOn(doors, side, side.length * share, height),
        })),
      ),
    ),
  );

  it.each(places)("stays inside the room: $name", ({ room, place }) => {
    const points = seenFloorStrips(room, place, FLOOR).flatMap((strip) =>
      strip ? [strip.near, strip.far] : [],
    );

    expect(points.length).toBeGreaterThan(0);
    expect(points.filter(([x, , z]) => !contains(room, x, z))).toEqual([]);
  });
});
