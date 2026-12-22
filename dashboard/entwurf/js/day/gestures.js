const STRIP_DRAG_STARTS_AFTER = 4;

function stripDragKind(element) {
  if (element?.matches(".phase-edge, .phase-time")) return "start";
  if (element?.matches(".phase-fade-end")) return "fade";
  return "undecided";
}

function decideStripDrag(dx, dy) {
  const isSideways = Math.abs(dx) > Math.abs(dy);
  drag.isDecided = true;
  if (drag.kind === "undecided" && isSideways && !drag.isOnPoint) drag.kind = "scrub";
  else if (drag.kind === "undecided")
    Object.assign(drag, lightDrag(focusedLamp(), drag.phaseIndex, "brightness"));
  else if (drag.kind === "start" && !isSideways) Object.assign(drag, { kind: "fade", isVertical: true });
  if (drag.kind !== "light") drag.changed = true;
}

function moveStripDrag(dx, dy) {
  const minutes = minutesOfWidth(dx);
  const { originalPhases, phaseIndex } = drag;
  const original = originalPhases[phaseIndex];
  if (drag.kind === "light") return dragLight((-dy / curveHeight()) * 100, 0);
  if (drag.kind === "scrub") showTime(timeAtX(drag.stripX + dx));
  if (drag.kind === "fade") setPhaseFade(phaseIndex, original.fade + (drag.isVertical ? -dy : minutes));
  if (drag.kind === "start") {
    drag.wantedStart = wrapMinutes(original.start + minutes);
    drag.pushedAway = setPhaseStart(phaseIndex, originalPhases, minutesIntoStrip(original.start) + minutes);
  }
  refresh();
}

function tapStrip({ kind, phaseIndex, phaseId, isOnPoint, stripX }) {
  if (kind !== "undecided") showTime(schedule.draft[phaseIndex].start);
  else if (isOnPoint) togglePhase(phaseId);
  else {
    view.phaseId = null;
    showTime(timeAtX(stripX));
  }
  refresh();
}

track.addEventListener("pointerdown", (event) => {
  if (event.button || event.target.closest("input, button, .halo, .phase-name")) return;
  const element = event.target.closest("[data-phase]");
  const box = track.getBoundingClientRect();
  const stripX = event.clientX - box.left;
  if (!element && event.clientY - box.top > strip.height) return;
  event.preventDefault();
  document.activeElement?.blur();
  stopFilm();
  if (element?.tabIndex === 0) element.focus({ preventScroll: true });
  track.setPointerCapture(event.pointerId);
  const phaseIndex = element
    ? phaseIndexOf(element.dataset.phase)
    : phaseIndexAt(schedule.draft, timeAtX(stripX));
  drag = {
    kind: stripDragKind(element),
    isOnStrip: true,
    isOnPoint: Boolean(element?.matches(".phase-point")),
    element: track,
    phaseIndex,
    phaseId: schedule.draft[phaseIndex].id,
    stripX,
    startPoint: pointInStage(event),
    originalPhases: copy(schedule.draft),
    undo: rememberLight(),
  };
  refresh();
});

track.addEventListener("pointermove", (event) => {
  if (drag?.element !== track) return;
  const point = pointInStage(event);
  const dx = point.x - drag.startPoint.x;
  const dy = point.y - drag.startPoint.y;
  if (!drag.isDecided) {
    if (Math.hypot(dx, dy) < STRIP_DRAG_STARTS_AFTER) return;
    decideStripDrag(dx, dy);
  }
  moveStripDrag(dx, dy);
});

for (const type of ["pointerup", "pointercancel"])
  track.addEventListener(type, () => {
    if (drag?.element !== track) return;
    const cancelled = type === "pointercancel";
    const finished = finishCourseDrag(cancelled);
    if (!finished.isDecided && !cancelled) tapStrip(finished);
  });
