const lampLight = (light, lamp) => light.lamps?.[lamp.id] ?? light;

const averageLight = (lights) => ({
  brightness: sum(lights.map((light) => light.brightness)) / lights.length,
  warmth: sum(lights.map((light) => light.warmth)) / lights.length,
});

const roomLight = (light, room) =>
  light.lamps && room.lamps.length ? averageLight(room.lamps.map((lamp) => lampLight(light, lamp))) : light;

const lightFor = (light, room, lamp) => (lamp ? lampLight(light, lamp) : roomLight(light, room));

function phaseIndexAt(phases, time) {
  const current = phases.findLastIndex((phase) => minutesIntoStrip(phase.start) <= minutesIntoStrip(time));
  return current < 0 ? phases.length - 1 : current;
}

function phaseLength(phases, index) {
  const next = phases[(index + 1) % phases.length];
  return wrapMinutes(next.start - phases[index].start) || DAY_MINUTES;
}

const fadeOf = (phases, index) => Math.min(phases[index].fade, phaseLength(phases, index) - 10);

function courseLight(phases, readLight, time) {
  const index = phaseIndexAt(phases, time);
  const fade = fadeOf(phases, index);
  const progress = fade > 0 ? clamp(wrapMinutes(time - phases[index].start) / fade, 0, 1) : 1;
  const eased = progress * progress * (3 - 2 * progress);
  const before = readLight(phases.at(index - 1).id);
  const after = readLight(phases[index].id);
  return {
    brightness: before.brightness + (after.brightness - before.brightness) * eased,
    warmth: before.warmth + (after.warmth - before.warmth) * eased,
  };
}

const draftLight = (room, lamp, time = shownTime()) =>
  courseLight(schedule.draft, (phaseId) => lightFor(room.draft[phaseId], room, lamp), time);

const homeLight = (time) => averageLight(litRooms().map((room) => draftLight(room, null, time)));

function actualLight(room, lamp) {
  if (live.room === room) return { ...draftLight(room, lamp), on: true };
  const readLight = (phaseId) => lightFor(room.applied[phaseId], room, lamp);
  const light = courseLight(schedule.applied, readLight, clockNow());
  return room.on ? { ...light, on: true } : { ...light, brightness: 0, on: false };
}

const picturedLight = (room, lamp) =>
  view.previewTime === null ? actualLight(room, lamp) : { ...draftLight(room, lamp), on: true };

const focusedLamp = () =>
  view.level === "room" && view.lamp && roomOf(view.lamp) === view.room ? view.lamp : null;

const shownPhaseIndex = () => phaseIndexAt(schedule.draft, shownTime());
const shownPhase = () => schedule.draft[shownPhaseIndex()];
const phaseIndexOf = (phaseId) => schedule.draft.findIndex((phase) => phase.id === phaseId);

function shownCourse() {
  const lamp = focusedLamp();
  return isHome() ? homeLight : (time) => draftLight(view.room, lamp, time);
}

function phaseLight(index) {
  const { id } = schedule.draft[index];
  if (isHome()) return averageLight(litRooms().map((room) => roomLight(room.draft[id], room)));
  return lightFor(view.room.draft[id], view.room, focusedLamp());
}

function timeOfFullLight(index) {
  const phases = schedule.draft;
  const { start } = phases[index];
  const fade = fadeOf(phases, index);
  const alreadyThere = shownPhaseIndex() === index && wrapMinutes(shownTime() - start) >= fade;
  return alreadyThere ? shownTime() : wrapMinutes(start + (fade + phaseLength(phases, index)) / 2);
}
