const MOST_PHASES = 8;
const LONGEST_FADE = 180;
const SHORTEST_PHASE = 30;
const PUSHED_AWAY_BELOW = 20;
const SUN_SNAP = 12;
const PHASE_NAMES = [
  [240, "Früh"],
  [360, "Morgen"],
  [480, "Vormittag"],
  [690, "Mittag"],
  [840, "Nachmittag"],
  [1020, "Vorabend"],
  [1110, "Abend"],
  [1230, "Spätabend"],
  [1380, "Nacht"],
];

const roundToFive = (minutes) => Math.round(minutes / 5) * 5;

function togglePhase(phaseId) {
  view.phaseId = view.phaseId === phaseId ? null : phaseId;
  showTime(timeOfFullLight(phaseIndexOf(phaseId)));
  refresh();
}

function removePhase(phaseId) {
  if (schedule.draft.length < 2) return;
  const time = timeOfFullLight(phaseIndexOf(phaseId));
  undoSteps.push(rememberLight());
  schedule.draft = schedule.draft.filter((phase) => phase.id !== phaseId);
  forgetLightsOfRemovedPhases();
  view.phaseId = view.hoveredPhaseId = null;
  showTime(time);
  refresh();
}

function renamePhase(phaseId, name) {
  undoSteps.push(rememberLight());
  schedule.draft[phaseIndexOf(phaseId)].name = name;
}

function splitTimeNear(time) {
  const minutes = Math.round(minutesIntoStrip(time) / 15) * 15;
  const fits =
    schedule.draft.length < MOST_PHASES &&
    minutes >= 15 &&
    minutes <= DAY_MINUTES - SHORTEST_PHASE &&
    schedule.draft.every((phase) => Math.abs(minutesIntoStrip(phase.start) - minutes) >= SHORTEST_PHASE);
  return fits ? timeInStrip(minutes) : null;
}

function freePhaseName(time) {
  const base = PHASE_NAMES.findLast(([from]) => time >= from)?.[1] ?? "Tiefnacht";
  const isTaken = (name) => schedule.draft.some((phase) => phase.name === name);
  let name = base;
  for (let number = 2; isTaken(name); number++) name = `${base} ${number}`;
  return name;
}

function splitPhase() {
  const start = splitTimeNear(shownTime());
  if (start === null) return;
  undoSteps.push(rememberLight());
  const divided = schedule.draft[phaseIndexAt(schedule.draft, start)];
  const phase = { id: newId("phase"), name: freePhaseName(start), start, fade: 30 };
  schedule.draft = [...schedule.draft, phase].sort(
    (a, b) => minutesIntoStrip(a.start) - minutesIntoStrip(b.start),
  );
  for (const room of rooms) room.draft[phase.id] = copy(room.draft[divided.id]);
  view.phaseId = phase.id;
  showTime(timeOfFullLight(phaseIndexOf(phase.id)));
  refresh();
}

const snapToSun = (minutes) =>
  Object.values(SUN)
    .map(minutesIntoStrip)
    .find((sunMinutes) => Math.abs(minutes - sunMinutes) <= SUN_SNAP) ?? minutes;

function setPhaseStart(index, originalPhases, wantedMinutes, { snaps = true } = {}) {
  const phases = copy(originalPhases);
  const phase = phases[index];
  const before = originalPhases[index - 1];
  const after = originalPhases[index + 1];
  const rounded = roundToFive(wantedMinutes);
  let minutes = snaps ? snapToSun(rounded) : rounded;
  let pushedAway = null;
  if (before && minutes < minutesIntoStrip(before.start) + PUSHED_AWAY_BELOW) {
    minutes = minutesIntoStrip(before.start);
    pushedAway = before;
  } else if (after && minutes > minutesIntoStrip(after.start) - PUSHED_AWAY_BELOW) {
    minutes = minutesIntoStrip(after.start);
    pushedAway = phase;
  }

  phase.start = timeInStrip(clamp(minutes, 15, DAY_MINUTES - SHORTEST_PHASE));
  delete phase.sun;
  const sunEvent = Object.keys(SUN).find((name) => SUN[name] === phase.start);
  if (sunEvent) phase.sun = sunEvent;
  schedule.draft = phases.filter(({ id }) => id !== pushedAway?.id);
  showTime(phase.start + (pushedAway === phase ? 0 : phase.fade / 2));
  return pushedAway?.name ?? "";
}

function setPhaseFade(index, minutes) {
  const phase = schedule.draft[index];
  const longest = Math.min(LONGEST_FADE, phaseLength(schedule.draft, index) - 15);
  phase.fade = clamp(roundToFive(minutes), 0, longest);
  showTime(phase.start + phase.fade / 2);
}
