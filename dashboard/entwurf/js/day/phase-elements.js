const HOVER_OPENS_AFTER = 140;
const HOVER_CLOSES_AFTER = 180;

const phaseElements = new Map();
let phaseHoverTimer = 0;

function appendPart(parent, className, phaseId, html = "") {
  const element = document.createElement("div");
  element.className = className;
  element.dataset.phase = phaseId;
  element.innerHTML = html;
  parent.append(element);
  return element;
}

function makeFocusable(element, role) {
  element.tabIndex = 0;
  element.setAttribute("role", role);
}

function handlePointKeys(point, phaseId) {
  point.addEventListener("keydown", (event) => {
    const brightnessStep = { ArrowUp: 5, ArrowDown: -5 }[event.key] ?? 0;
    const warmthStep = { ArrowLeft: -5, ArrowRight: 5 }[event.key] ?? 0;
    if (event.key === "Enter") togglePhase(phaseId);
    else if (event.key === "Delete") removePhase(phaseId);
    else if (brightnessStep || warmthStep)
      stepLight(focusedLamp(), phaseIndexOf(phaseId), brightnessStep, warmthStep);
    else return;
    event.preventDefault();
  });
}

function handleTimeKeys(timeTag, phaseId) {
  timeTag.addEventListener("keydown", (event) => {
    const startStep = { ArrowLeft: -5, ArrowRight: 5 }[event.key] ?? 0;
    const fadeStep = { ArrowUp: 5, ArrowDown: -5 }[event.key] ?? 0;
    if (!startStep && !fadeStep) return;
    event.preventDefault();
    undoSteps.push(rememberLight());
    const index = phaseIndexOf(phaseId);
    const phase = schedule.draft[index];
    if (startStep)
      setPhaseStart(index, copy(schedule.draft), minutesIntoStrip(phase.start) + startStep, { snaps: false });
    else setPhaseFade(index, phase.fade + fadeStep);
    refresh();
  });
}

function handleNaming(nameTag, phaseId) {
  const startNaming = () =>
    editName(nameTag, schedule.draft[phaseIndexOf(phaseId)].name, (name) => renamePhase(phaseId, name));
  nameTag.addEventListener("click", startNaming);
  nameTag.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || nameTag.isContentEditable) return;
    event.preventDefault();
    startNaming();
  });
}

function handlePhaseHover(point, halo, phaseId) {
  const showRing = (id, delay) => {
    clearTimeout(phaseHoverTimer);
    phaseHoverTimer = setTimeout(() => {
      view.hoveredPhaseId = id;
      stripNeedsDrawing = true;
    }, delay);
  };
  point.addEventListener("pointerenter", (event) => {
    if (event.pointerType === "mouse" && !drag) showRing(phaseId, HOVER_OPENS_AFTER);
  });
  halo.addEventListener("pointerenter", (event) => {
    if (event.pointerType === "mouse" && !drag) clearTimeout(phaseHoverTimer);
  });
  for (const element of [point, halo])
    element.addEventListener("pointerleave", () => showRing(null, HOVER_CLOSES_AFTER));
}

function createPhaseElements(phaseId) {
  const phases = byId("phases");
  const elements = {
    edge: appendPart(phases, "phase-edge", phaseId),
    fadeEnd: appendPart(phases, "phase-fade-end", phaseId),
    point: appendPart(phases, "phase-point", phaseId, "<i></i>"),
    name: appendPart(phases, "phase-name", phaseId),
    halo: appendPart(
      phases,
      "halo",
      phaseId,
      `${RING_HTML}<button class="ring-button" aria-label="Abschnitt entfernen" title="Entfernen">${ICONS.bin}</button>`,
    ),
    time: appendPart(byId("times"), "phase-time", phaseId, "<span></span>"),
  };
  makeFocusable(elements.point, "slider");
  makeFocusable(elements.time, "slider");
  makeFocusable(elements.name, "button");
  elements.point.setAttribute("aria-valuemin", 1);
  elements.point.setAttribute("aria-valuemax", 100);

  handlePointKeys(elements.point, phaseId);
  handleTimeKeys(elements.time, phaseId);
  handleNaming(elements.name, phaseId);
  handlePhaseHover(elements.point, elements.halo, phaseId);
  elements.halo.querySelector(".ring-button").onclick = () => removePhase(phaseId);
  attachRing(elements.halo, {
    isOnLamp: false,
    target: () => ({ lamp: focusedLamp(), phaseIndex: phaseIndexOf(phaseId) }),
  });
  return elements;
}

function elementsOfPhase({ id }) {
  if (!phaseElements.has(id)) phaseElements.set(id, createPhaseElements(id));
  return phaseElements.get(id);
}

function clearRemovedPhases() {
  for (const [phaseId, elements] of phaseElements) {
    const isGone = phaseIndexOf(phaseId) < 0;
    for (const element of Object.values(elements)) element.hidden = isGone;
    if (!isGone || drag) continue;
    for (const element of Object.values(elements)) element.remove();
    phaseElements.delete(phaseId);
  }
}
