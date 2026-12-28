import { beforeEach, describe, expect, it } from "vitest";
import type { HomeSchema } from "../../src/api/generated/src/home";
import { changeBetween, planOf, savedHomeFrom } from "../../src/api/wire";
import { freeId } from "../../src/core/collections";
import { SAMPLE_HOME } from "../../src/demo/sample-home";
import { Home } from "../../src/home/home";

let home: Home;
let fromBackend: HomeSchema;

beforeEach(() => {
  const plan = planOf(new Home(SAMPLE_HOME));
  fromBackend = {
    sun: { rise: 465, set: 960 },
    phases: plan.phases,
    rooms: Object.values(plan.rooms),
    doors: plan.doors,
    spare: [],
    waitingRooms: [],
  };
  home = new Home(savedHomeFrom(fromBackend));
});

const roomNamed = (name: string) => home.rooms.find((room) => room.name === name)!;

describe("sending changes", () => {
  it("keeps live climate separate from edits and clears missing readings", () => {
    const before = planOf(home);
    const flur = { temperature: 20.5, humidity: 65, advice: "ventilate" };
    home.adopt(savedHomeFrom({ ...fromBackend, climate: { flur } }));
    expect(home.climate.get("flur")).toEqual(flur);
    expect(changeBetween(before, planOf(home))).toBeNull();
    home.adopt(savedHomeFrom(fromBackend));
    expect(home.climate.size).toBe(0);
  });

  it("uses the saved heating schedule without sending simulated temperatures back", () => {
    const before = planOf(home);
    const flur = roomNamed("Flur");
    const heating = {
      flur: [
        { minute: 0, home: 16, away: 16 },
        { minute: 390, home: 21.5, away: 17 },
        { minute: 1350, home: 16, away: 16 },
      ],
    };
    home.adopt(savedHomeFrom({ ...fromBackend, heating }));
    expect(home.temperatureAt(flur, 389.9, false)).toBe(16);
    expect(home.temperatureAt(flur, 390, false)).toBe(21.5);
    expect(home.temperatureAt(flur, 390, true)).toBe(17);
    expect(home.temperatureAt(flur, 1350, true)).toBe(16);
    expect(home.temperatureAt(flur, 1440, false)).toBe(16);
    expect(home.temperatureAt(roomNamed("Schlafzimmer"), 390, true)).toBeNull();
    expect(changeBetween(before, planOf(home))).toBeNull();
    home.adopt(savedHomeFrom(fromBackend));
    expect(home.temperatureAt(flur, 390, false)).toBeNull();
  });

  it("keeps scene options and colored overrides through an edit", () => {
    const room = fromBackend.rooms[0];
    const phase = fromBackend.phases[0].id;
    const lamp = room.lamps[0].id;
    room.hueScenes = { sunset: "Sonnenuntergang" };
    room.canAdapt = true;
    room.applied[phase] = {
      hueBase: "sunset",
      brightness: 40,
      warmth: 50,
      adaptive: true,
      lamps: { [lamp]: { brightness: 12, warmth: 0, color: "#FF914D" } },
    };
    home.adopt(savedHomeFrom(fromBackend));
    const before = planOf(home);
    const office = roomNamed(room.name);
    expect(office.hueScenes).toEqual(room.hueScenes);
    expect(office.canAdapt).toBe(true);
    office.draft[phase].brightness = 30;
    expect(changeBetween(before, planOf(home))).toBeNull();
    home.applyDraft();
    const update = changeBetween(before, planOf(home))!;
    expect(update.rooms![room.id]!.applied[phase]).toMatchObject({
      ...room.applied[phase],
      brightness: 30,
    });
  });

  it("sends nothing for a home that was only received", () => {
    const received = planOf(home);

    home.adopt(savedHomeFrom(structuredClone(fromBackend)));

    expect(changeBetween(received, planOf(home))).toBeNull();
  });

  it("sends only the rooms, phases and doors that differ", () => {
    const before = planOf(home);
    roomNamed("Flur").name = "Diele";
    home.doors.pop();

    const change = changeBetween(before, planOf(home))!;

    expect(Object.keys(change).sort()).toEqual(["doors", "rooms"]);
    expect(Object.keys(change.rooms!)).toEqual(["flur"]);
    expect(change.doors).toHaveLength(2);
  });

  it("sends light only after it was applied", () => {
    const before = planOf(home);
    roomNamed("Flur").draft.tag.brightness = 12;
    expect(changeBetween(before, planOf(home))).toBeNull();

    home.applyDraft();

    expect(changeBetween(before, planOf(home))!.rooms!.flur!.applied.tag.brightness).toBe(12);
  });

  it("names a room that left the plan", () => {
    const before = planOf(home);
    home.letWait(roomNamed("Schlafzimmer"));

    expect(changeBetween(before, planOf(home))).toEqual({ rooms: { schlafzimmer: null } });
  });
});

describe("a change from elsewhere", () => {
  it("keeps light that is not applied yet", () => {
    const flur = roomNamed("Flur");
    flur.draft.tag.brightness = 12;
    const rooms = fromBackend.rooms.map((room) => ({ ...room, holdSeconds: 77 }));

    home.adopt(savedHomeFrom({ ...fromBackend, rooms }));

    expect(home.rooms[1]).toBe(flur);
    expect(flur.holdSeconds).toBe(77);
    expect(flur.draft.tag.brightness).toBe(12);
    expect(home.hasUnappliedChanges).toBe(true);
  });

  it("gives every room light for a new phase, even beside unapplied light", () => {
    roomNamed("Flur").draft.tag.brightness = 12;
    const noon = { id: "mittag", name: "Mittag", start: 720, fade: 30 };
    const rooms = fromBackend.rooms.map((room) => ({
      ...room,
      applied: { ...room.applied, mittag: { brightness: 70, warmth: 10 } },
    }));

    home.adopt(savedHomeFrom({ ...fromBackend, rooms, phases: [...fromBackend.phases, noon] }));

    for (const room of home.rooms) expect(room.draft.mittag).toEqual({ brightness: 70, warmth: 10 });
    expect(home.phases).toHaveLength(5);
  });

  it("brings the devices of a room that waited into the tray", () => {
    const bedroom = roomNamed("Schlafzimmer");
    home.letWait(bedroom);
    const [waiting] = home.waitingRooms;

    home.bringBack(waiting);

    expect(home.waitingRooms).toEqual([]);
    expect(home.spare).toHaveLength(4);
  });
});

describe("a readable id", () => {
  it("comes from the name and stays free", () => {
    expect(freeId("Spätabend", [])).toBe("spaetabend");
    expect(freeId("Raum 2", [{ id: "raum-2" }])).toBe("raum-2-2");
    expect(freeId("2. Büro", [])).toBe("buero");
    expect(freeId("???", [])).toBe("neu");
  });
});
