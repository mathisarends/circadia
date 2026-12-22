const HARDLY_DIFFERENT = 2;

function rememberLight() {
  const phases = copy(schedule.draft);
  const drafts = new Map(rooms.map((room) => [room, copy(room.draft)]));
  return () => {
    schedule.draft = copy(phases);
    for (const [room, draft] of drafts) room.draft = copy(draft);
  };
}

const lightsOfPhase = (phaseId) => new Map(rooms.map((room) => [room, copy(room.draft[phaseId])]));

const shifted = (light, brightnessStep, warmthStep) => ({
  brightness: Math.round(clamp(light.brightness + brightnessStep, 1, 100)),
  warmth: Math.round(clamp(light.warmth + warmthStep, 0, 100)),
});

const looksLike = (a, b) =>
  Math.abs(a.brightness - b.brightness) <= HARDLY_DIFFERENT &&
  Math.abs(a.warmth - b.warmth) <= HARDLY_DIFFERENT;

function shiftLampLight(lamp, phaseId, before, brightnessStep, warmthStep) {
  const room = roomOf(lamp);
  const { lamps = {}, ...base } = before.get(room);
  const { [lamp.id]: ownLight = base, ...others } = lamps;
  const light = shifted(ownLight, brightnessStep, warmthStep);
  const ownLights = looksLike(light, base) ? others : { ...others, [lamp.id]: light };
  room.draft[phaseId] = Object.keys(ownLights).length ? { ...base, lamps: ownLights } : base;
}

function shiftRoomLight(room, phaseId, before, brightnessStep, warmthStep) {
  const { lamps, ...base } = before.get(room);
  const light = shifted(base, brightnessStep, warmthStep);
  if (lamps)
    light.lamps = Object.fromEntries(
      Object.entries(lamps).map(([id, ownLight]) => [id, shifted(ownLight, brightnessStep, warmthStep)]),
    );
  room.draft[phaseId] = light;
}

function shiftLight(lamp, phaseId, before, brightnessStep, warmthStep) {
  if (lamp) return shiftLampLight(lamp, phaseId, before, brightnessStep, warmthStep);
  for (const room of isHome() ? rooms : [view.room])
    shiftRoomLight(room, phaseId, before, brightnessStep, warmthStep);
}

function stepLight(lamp, phaseIndex, brightnessStep, warmthStep) {
  const { id } = schedule.draft[phaseIndex];
  const time = timeOfFullLight(phaseIndex);
  undoSteps.push(rememberLight());
  hints.lightWasChanged = true;
  shiftLight(lamp, id, lightsOfPhase(id), brightnessStep, warmthStep);
  showTime(time);
  refresh();
}

function lightDrag(lamp, phaseIndex, axis) {
  const { id } = schedule.draft[phaseIndex];
  return {
    kind: "light",
    lamp,
    phaseIndex,
    phaseId: id,
    axis,
    before: lightsOfPhase(id),
    was: lamp ? lampLight(roomOf(lamp).draft[id], lamp) : phaseLight(phaseIndex),
    time: timeOfFullLight(phaseIndex),
  };
}

function dragLight(brightnessStep, warmthStep) {
  if (!drag.changed) {
    drag.changed = hints.lightWasChanged = true;
    if (drag.isOnLamp) drag.element.classList.add("held");
  }
  marks.classList.add("busy");
  shiftLight(drag.lamp, drag.phaseId, drag.before, brightnessStep, warmthStep);
  showTime(drag.time);
  refresh();
}

function forgetLightsOfRemovedPhases() {
  for (const room of rooms)
    for (const phaseId of Object.keys(room.draft)) if (phaseIndexOf(phaseId) < 0) delete room.draft[phaseId];
}

function finishCourseDrag(cancelled) {
  const finished = drag;
  drag = null;
  marks.classList.remove("busy");
  finished.element.classList.remove("held");
  if (finished.changed && cancelled) finished.undo();
  else if (finished.changed && finished.kind !== "scrub") {
    undoSteps.push(finished.undo);
    forgetLightsOfRemovedPhases();
  }
  if (phaseIndexOf(view.phaseId) < 0) view.phaseId = null;
  refresh();
  return finished;
}
