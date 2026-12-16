import assert from "node:assert/strict";
import test from "node:test";
import {
  clock,
  explanation,
  firstMinute,
  initial,
  requestPath,
  roomIsLit,
  roomTitle,
  timeOfDay,
  title,
} from "../src/scenario.ts";

test("the initial comparison and midnight use local minutes", () => {
  assert.equal(clock(initial.minute), "21:30");
  assert.equal(clock(0), "00:00");
  assert.equal(clock(1439), "23:59");
  assert.equal(requestPath(initial), "/api/simulation?minute=1290&lux=15&occupied=true");
  const scenario = { minute: 0, day: "2026-12-13", occupied: false, lux: 0 };
  assert.equal(
    requestPath(scenario),
    "/api/simulation?minute=0&lux=0&occupied=false&day=2026-12-13",
  );
});

test("phase and minute jumps respect a sunset with seconds", () => {
  assert.equal(firstMinute("15:51:37"), 952);
  assert.equal(firstMinute("22:00:00"), 1320);
  assert.equal(timeOfDay(952, "evening"), "Abend");
  assert.equal(timeOfDay(952, "day"), "Tag");
  assert.equal(timeOfDay(0, null), "Nacht");
});

test("the active count distinguishes skipped, unlit, mixed and native scenes", () => {
  assert.equal(roomIsLit({ scene: null, lamps: [] }), false);
  assert.equal(roomIsLit({ scene: "off", lamps: [{ brightness: 0 }] }), false);
  assert.equal(roomIsLit({ scene: "movie", lamps: [{ brightness: 0 }, { brightness: 20 }] }), true);
  assert.equal(roomIsLit({ scene: "hue", lamps: [] }), true);
});

test("room aliases, including arbitrary YAML names, render as text", () => {
  assert.equal(title("kueche"), "Küche");
  assert.equal(title("mein_raum"), "Mein raum");
  assert.equal(title("constructor"), "Constructor");
});

test("a room shows its own name and falls back to its key", () => {
  assert.equal(roomTitle({ room: "bad", label: "Gäste-WC" }), "Gäste-WC");
  assert.equal(roomTitle({ room: "kueche", label: "kueche" }), "Küche");
});

test("a room that ignores daylight does not mention a threshold", () => {
  const room = { reason: "occupied", target: "hell", threshold_lux: null };
  assert.equal(
    explanation(room, 500),
    "Dieser Raum schaltet unabhängig vom Tageslicht ein. Circadia wählt „Hell“ nach Zeitplan.",
  );
});
