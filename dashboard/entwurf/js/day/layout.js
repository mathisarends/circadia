const RING_NEEDS = 90;
const POINT_WIDTH = 46;
const SPLIT_BUTTON_WIDTH = 38;

function spreadOut(positions, widths) {
  const spread = [...positions];
  for (let round = 0; round < 16; round++) {
    for (let index = 1; index < spread.length; index++) {
      const overlap = (widths[index - 1] + widths[index]) / 2 - spread[index] + spread[index - 1];
      if (overlap <= 0) continue;
      spread[index - 1] -= overlap / 2;
      spread[index] += overlap / 2;
    }
    spread.forEach((x, index) => {
      spread[index] = clamp(x, widths[index] / 2, strip.width - widths[index] / 2);
    });
  }
  return spread;
}

function shiftIntoWidth(x, halfWidth, width) {
  if (x < halfWidth) return `${halfWidth - x}px`;
  if (x > width - halfWidth) return `${width - halfWidth - x}px`;
  return "0px";
}

function phaseMiddles() {
  const phases = schedule.draft;
  const middles = phases.map((phase, index) => {
    const lightIsThere = minutesIntoStrip(phase.start) + fadeOf(phases, index);
    const next = phases[index + 1];
    return xOfMinutes((lightIsThere + (next ? minutesIntoStrip(next.start) : DAY_MINUTES)) / 2);
  });
  return spreadOut(
    middles,
    phases.map(() => POINT_WIDTH),
  );
}

function placePhaseNames(elements, middles) {
  const phases = schedule.draft;
  const starts = phases.map((phase) => xOfTime(phase.start));
  const ends = [...starts.slice(1), xOfMinutes(DAY_MINUTES)];
  const names = elements.map(({ name }) => name);
  names.forEach((name, index) => {
    if (!name.isContentEditable) setText(name, phases[index].name);
  });
  names.forEach((name, index) => {
    const isFree = isNarrow() || name.isContentEditable;
    name.style.maxWidth = isFree ? "" : `${Math.max(0, ends[index] - starts[index] - 14)}px`;
  });
  const widths = names.map((name) => name.offsetWidth);
  const insidePhase = (x, index) => {
    const left = starts[index] + widths[index] / 2 + 6;
    return clamp(x, left, Math.max(left, ends[index] - widths[index] / 2 - 6));
  };
  const positions = isNarrow()
    ? spreadOut(
        middles,
        widths.map((width) => width + 6),
      )
    : middles.map(insidePhase);
  names.forEach((name, index) => {
    placeElement(name, positions[index], strip.height - 26);
    name.classList.toggle("here", index === shownPhaseIndex());
    name.setAttribute("aria-label", `${phases[index].name} umbenennen`);
  });
}

function placeTimeTag(timeTag, phase, x) {
  timeTag.style.transform = `translateX(${x.toFixed(1)}px) translateX(-50%)`;
  timeTag.style.setProperty("--tick", `${(xOfTime(phase.start) - x).toFixed(1)}px`);
  setText(timeTag.lastElementChild, clockText(phase.start));
  const showsSun = timeTag.children.length > 1;
  if (phase.sun && !showsSun) timeTag.insertAdjacentHTML("afterbegin", ICONS.sun);
  if (!phase.sun && showsSun) timeTag.firstElementChild.remove();
  timeTag.classList.toggle("held", isTimingDrag() && drag.phaseId === phase.id);
  timeTag.setAttribute("aria-label", `${phase.name} beginnt`);
  timeTag.setAttribute("aria-valuetext", `${clockText(phase.start)}, Übergang ${phase.fade} Minuten`);
}

function placeSplitButton(splitTime, x) {
  const button = byId("split");
  button.hidden = splitTime === null;
  if (button.hidden) return;
  button.style.transform = `translateX(${x.toFixed(1)}px) translateX(-50%)`;
  button.title = `Neuer Abschnitt ab ${clockText(splitTime)}`;
  button.setAttribute("aria-label", button.title);
}

function placeTimeRow(elements) {
  const splitTime = drag || view.film ? null : splitTimeNear(shownTime());
  const tags = schedule.draft.map((phase, index) => ({
    x: xOfTime(phase.start),
    width: phase.sun ? 68 : 50,
    place: (x) => placeTimeTag(elements[index].time, phase, x),
  }));
  const splitTag = {
    x: xOfTime(shownTime()),
    width: SPLIT_BUTTON_WIDTH,
    place: (x) => placeSplitButton(splitTime, x),
  };
  if (splitTime === null) splitTag.place(0);
  const row = (splitTime === null ? tags : [...tags, splitTag]).sort((a, b) => a.x - b.x);
  const positions = spreadOut(
    row.map((tag) => tag.x),
    row.map((tag) => tag.width),
  );
  row.forEach((tag, index) => tag.place(positions[index]));
}

const isPullingLightOf = (phase) =>
  drag?.kind === "light" && Boolean(drag.isOnStrip) && drag.phaseId === phase.id;

const isRingOpen = (phase) =>
  isPullingLightOf(phase) ||
  (!drag && !view.film && (view.phaseId === phase.id || view.hoveredPhaseId === phase.id));

const ringCaption = () => focusedLamp()?.name ?? (isHome() ? "Alle Räume" : "Alle Lampen");

function placePhasePoint(point, phase, light, x, y) {
  const isHere = phase === shownPhase();
  placeElement(point, x, y);
  point.style.setProperty("--light", lampColor(light.warmth));
  point.classList.toggle("here", isHere);
  point.classList.toggle("first", isHere && !hints.lightWasChanged);
  point.classList.toggle("open", isRingOpen(phase));
  point.setAttribute("aria-label", `Licht: ${phase.name}`);
  point.setAttribute("aria-valuenow", Math.round(light.brightness));
  point.setAttribute("aria-valuetext", lightText(light));
}

function placePhaseRing(halo, phase, light, x, y) {
  const isPulling = isPullingLightOf(phase);
  const isOpen = isRingOpen(phase);
  halo.classList.toggle("open", isOpen);
  halo.classList.toggle("held", isPulling && Boolean(drag.changed));
  halo.classList.toggle("new", isOpen && !hints.lightWasChanged);
  halo.classList.toggle("chosen", view.phaseId === phase.id && schedule.draft.length > 1);
  if (!isOpen) return;
  placeElement(halo, x, drag?.element === halo ? drag.ringY : y);
  halo.style.setProperty("--shift", shiftIntoWidth(x, RING_NEEDS, strip.width));
  updateRing(halo, {
    light,
    before: isPulling ? drag.was : null,
    axis: isPulling ? drag.axis : null,
    caption: ringCaption(),
  });
}

function placePhaseEdges({ edge, fadeEnd }, phase, index, lightAt) {
  const top = yOfBrightness(lightAt(phase.start).brightness) + 12;
  const isHeld = isTimingDrag() && drag.phaseId === phase.id;
  placeElement(edge, xOfTime(phase.start), top);
  edge.style.height = `${strip.height - top}px`;
  edge.classList.toggle("held", isHeld);

  const end = phase.start + fadeOf(schedule.draft, index);
  fadeEnd.hidden = isNarrow() || minutesIntoStrip(end) < minutesIntoStrip(phase.start);
  placeElement(fadeEnd, xOfTime(end), yOfBrightness(lightAt(end).brightness));
  fadeEnd.classList.toggle("held", isHeld && drag.kind === "fade");
}

function shownCourses() {
  if (isHome()) return [homeLight, ...litRooms().map((room) => (time) => draftLight(room, null, time))];
  return [null, ...view.room.lamps].map((lamp) => (time) => draftLight(view.room, lamp, time));
}

function placePlayButtons(points) {
  const buttonsEndAt = isNarrow() ? 118 : 128;
  const heights = points.filter(({ x }) => x - 24 < buttonsEndAt).map(({ y }) => y - 14);
  for (const lightAt of shownCourses())
    for (let x = STRIP_SIDE; x <= buttonsEndAt + 6; x += 6)
      heights.push(yOfBrightness(lightAt(timeAtX(x)).brightness));
  const crest = Math.min(strip.height, ...heights);
  byId("playback").style.transform = `translateY(${(crest - 12).toFixed(1)}px)`;
  const openRings = points.filter(({ phase }) => isRingOpen(phase));
  stage.classList.toggle(
    "crowded",
    openRings.some(({ x }) => x - 96 < buttonsEndAt),
  );
  stage.classList.toggle("ringed", openRings.length > 0);
}

const SUN_TEXT = { rise: "Sonnenaufgang", set: "Sonnenuntergang" };

function timingText() {
  const phase = schedule.draft[phaseIndexOf(drag.phaseId)];
  if (drag.pushedAway) return { title: drag.pushedAway, detail: "fällt weg", time: drag.wantedStart };
  if (drag.kind === "fade")
    return { title: phase.fade ? `${phase.fade} min` : "Sofort", detail: "Übergang", time: phase.start };
  return { title: clockText(phase.start), detail: SUN_TEXT[phase.sun] ?? "", time: phase.start };
}

function lateVisitText() {
  if (drag || view.film || view.previewTime === null || isHome()) return null;
  const shownX = xOfTime(shownTime());
  const visit = view.room.visits.find(
    (candidate) => cameTooLate(candidate) && Math.abs(xOfTime(candidate.time) - shownX) < 7,
  );
  return visit && { title: lateText(visit), detail: "", time: shownTime() };
}

function updateBubble() {
  const bubble = byId("bubble");
  const text = isTimingDrag() && drag.changed ? timingText() : lateVisitText();
  bubble.hidden = !text;
  if (!text) return;
  setText(bubble.firstElementChild, text.title);
  setText(bubble.lastElementChild, text.detail);
  const half = bubble.offsetWidth / 2;
  bubble.style.transform = `translateX(${clamp(xOfTime(text.time), half, strip.width - half) - half}px)`;
}

function layoutStrip() {
  clearRemovedPhases();
  const lightAt = shownCourse();
  const elements = schedule.draft.map(elementsOfPhase);
  const middles = phaseMiddles();
  placePhaseNames(elements, middles);
  placeTimeRow(elements);
  const points = schedule.draft.map((phase, index) => {
    const light = phaseLight(index);
    const x = middles[index];
    const y = yOfBrightness(light.brightness);
    placePhasePoint(elements[index].point, phase, light, x, y);
    placePhaseRing(elements[index].halo, phase, light, x, y);
    placePhaseEdges(elements[index], phase, index, lightAt);
    return { phase, x, y };
  });
  placePlayButtons(points);
  stage.classList.toggle("pulling", Boolean(drag?.isOnStrip && drag.changed));
  updateBubble();
}
