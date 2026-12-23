import { beforeEach, describe, expect, it } from "vitest";
import { nearestFreePlace } from "../../src/home/docking";
import { letDoorsFollow, rememberDoors } from "../../src/home/door-following";
import { doorSpots, doorsOf, giveMissingDoors, nearestDoorPlace, roomsBeside } from "../../src/home/doors";
import { Home } from "../../src/home/home";
import { areaOf } from "../../src/home/outline";
import { createReshaper } from "../../src/home/reshaping";
import {
  contains,
  floorOf,
  keepInside,
  outlineOf,
  rectanglesOf,
  wallsOf,
} from "../../src/home/room-geometry";
import { SAMPLE_HOME } from "../../src/demo/sample-home";
import type { Room } from "../../src/home/types";
import { isSoundPlan } from "../support/plan-checks";

const NARROWEST = 0.899;

let home: Home;
let office: Room;
let corridor: Room;
let bedroom: Room;

beforeEach(() => {
  home = new Home(SAMPLE_HOME);
  [office, corridor, bedroom] = home.rooms;
});

const wallFacing = (room: Room, nx: number, nz: number) => ({
  index: wallsOf(room).find((wall) => wall.nx === nx && wall.nz === nz)!.index,
  isCorner: false,
});

const cornerAt = (room: Room, x: number, z: number) => ({
  index: outlineOf(room).findIndex((corner) => corner[0] === x && corner[1] === z),
  isCorner: true,
});

const doorById = (id: string) => home.doors.find((door) => door.id === id)!;

describe("reshaping", () => {
  it("lets the corridor flow around the office as an L and back again", () => {
    Object.assign(corridor, createReshaper(home.rooms, corridor, wallFacing(corridor, 0, -1))(4, 8.5));

    expect(corridor.shape).toHaveLength(6);
    expect(areaOf(corridor.shape!)).toBeCloseTo(5.3 * 1.4 + 2.2 * 3.6);
    expect(isSoundPlan(home)).toBe(true);

    const { index } = wallsOf(corridor).find((wall) => wall.nz === -1 && wall.line > 8)!;
    Object.assign(corridor, createReshaper(home.rooms, corridor, { index, isCorner: false })(4, 5.02));

    expect(corridor).toMatchObject({ shape: null, depth: 1.4 });
  });

  it("cuts an L when a corner is pulled inward, and the inner corner changes the cut", () => {
    Object.assign(bedroom, createReshaper(home.rooms, bedroom, cornerAt(bedroom, 3.9, 0))(2.4, 1.3));

    expect(bedroom.shape).toHaveLength(6);
    expect(contains(bedroom, ...keepInside(bedroom, 3.5, 0.5, 0.22))).toBe(true);

    const pullInnerCorner = createReshaper(home.rooms, bedroom, cornerAt(bedroom, 2.4, 1.3));
    expect(pullInnerCorner(1.5, 2)!.shape).toContainEqual([1.5, 2]);
    expect(pullInnerCorner(3.95, 0.02)?.shape ?? null).toBeNull();
  });

  it("moves walls and corners outward, but keeps rooms wide enough and out of their neighbours", () => {
    const pullRightWall = createReshaper(home.rooms, bedroom, wallFacing(bedroom, -1, 0));
    expect(pullRightWall(4.8, 1)!.width).toBe(4.8);
    expect(pullRightWall(0.4, 1)).toBeNull();

    const pullTowardsCorridor = createReshaper(home.rooms, bedroom, wallFacing(bedroom, 0, -1));
    expect(pullTowardsCorridor(1, 7)!.depth).toBe(3.6);

    const pullCorner = createReshaper(home.rooms, bedroom, cornerAt(bedroom, 3.9, 0));
    expect(pullCorner(4.6, -0.8)).toMatchObject({ width: 4.6, z: -0.8, depth: 4.4 });
  });
});

describe("doors", () => {
  it("snap to the nearest wall and leave each other room", () => {
    const others = home.doors.filter(({ id }) => id !== "tuer-arbeitszimmer");
    const spots = doorSpots(home, others);

    expect(nearestDoorPlace(spots, { x: 1.6, z: 5.3 }, { snaps: true })).toMatchObject({ x: 1.55, z: 5 });
    const besideOther = nearestDoorPlace(spots, { x: 1.95, z: 3.6 }, { snaps: true })!;
    expect(Math.abs(besideOther.x - 1.95)).toBeGreaterThanOrEqual(0.99);
  });

  it("follow their room, and a room that needs a door gets one", () => {
    const remembered = rememberDoors(home);
    bedroom.x = 1;
    letDoorsFollow(home, remembered, bedroom, 1, 0);
    expect(doorById("tuer-schlafzimmer").x).toBe(2.95);

    bedroom.x = 20;
    letDoorsFollow(home, remembered, bedroom, 20, 0);
    expect(doorsOf(home, bedroom)).toEqual([]);

    bedroom.x = 0;
    bedroom.wantsDoor = true;
    giveMissingDoors(home);
    expect(roomsBeside(home.rooms, doorsOf(home, bedroom)[0])).toContain(corridor);
  });
});

describe("any sequence of changes", () => {
  const seeds = Array.from({ length: 400 }, (_, index) => index + 1);
  const createRandom = (seed: number) => {
    let state = seed;
    return () => (state = (state * 16807) % 2147483647) / 2147483647;
  };

  function expectSoundHome(context: string) {
    const isWideEnough = home.rooms
      .flatMap(rectanglesOf)
      .every(({ width, depth }) => width > NARROWEST && depth > NARROWEST);
    if (!isWideEnough || !isSoundPlan(home)) expect.fail(context);
  }

  it("keeps the rooms apart and every door in a wall", { timeout: 30_000 }, () => {
    for (const seed of seeds) {
      const random = createRandom(seed);
      home = new Home(SAMPLE_HOME);
      for (let step = 0; step < 8; step++) {
        const context = `seed ${seed}, step ${step}`;
        const room = home.rooms[Math.floor(random() * 3)];
        const doorsBefore = rememberDoors(home);
        const grip = { index: Math.floor(random() * outlineOf(room).length), isCorner: random() > 0.5 };
        const floor = createReshaper(home.rooms, room, grip)(random() * 10 - 2, random() * 12 - 2);
        if (floor) Object.assign(room, floor);
        letDoorsFollow(home, doorsBefore, room, 0, 0);
        expectSoundHome(`${context}: reshaped`);

        const moved = home.rooms[(step + 1) % 3];
        const { x, z } = moved;
        const doorsBeforeMove = rememberDoors(home);
        const goal = [x + random() * 4 - 2, z + random() * 4 - 2] as const;
        Object.assign(moved, nearestFreePlace(home.rooms, moved, ...goal));
        letDoorsFollow(home, doorsBeforeMove, moved, moved.x - x, moved.z - z);
        expectSoundHome(`${context}: moved`);

        if (random() > 0.5) for (const each of home.rooms) each.wantsDoor = true;
        giveMissingDoors(home);
        expectSoundHome(`${context}: doors added`);
      }
    }
  });
});

describe("remembering the home", () => {
  it("brings back rooms, doors, devices and lights, but not names", () => {
    const [lamp] = office.lamps;
    const undo = home.remember();
    const floorBefore = floorOf(bedroom);
    const lightBefore = { ...bedroom.draft.abend };

    Object.assign(bedroom, { x: 9, name: "Gästezimmer" });
    bedroom.draft.abend.brightness = 99;
    home.phases.pop();
    home.doors.pop();
    home.moveDeviceTo(lamp, null);
    home.rooms.splice(1, 1);
    undo();

    expect(home.rooms).toEqual([office, corridor, bedroom]);
    expect(floorOf(bedroom)).toEqual(floorBefore);
    expect(bedroom.name).toBe("Gästezimmer");
    expect(bedroom.draft.abend).toEqual(lightBefore);
    expect(home.phases).toEqual(SAMPLE_HOME.phases);
    expect(home.doors).toEqual(SAMPLE_HOME.doors);
    expect(home.roomOf(lamp)).toBe(office);
    expect(home.spare).not.toContain(lamp);
  });
});
