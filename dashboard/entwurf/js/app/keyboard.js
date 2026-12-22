function removeUnderMouse() {
  const phaseId = view.phaseId ?? view.hoveredPhaseId;
  const { device, door, room } = thingsUnderMouse();
  if (phaseId) removePhase(phaseId);
  else if (view.lamp ?? device) removeDevice(view.lamp ?? device);
  else if (door) removeDoor(door);
  else removeRoom(room);
}

function renameUnderMouse() {
  const { room } = thingsUnderMouse();
  if (!isHome()) nameShownRoom();
  else if (room) nameRoomOnLabel(room);
}

function stepBack() {
  if (view.phaseId) {
    view.phaseId = null;
    stripNeedsDrawing = true;
  } else if (view.lamp) chooseLamp(null);
  else if (!isHome()) showHome();
}

const PLAIN_KEYS = {
  Escape: stepBack,
  Delete: removeUnderMouse,
  Backspace: removeUnderMouse,
  F2: renameUnderMouse,
  n: () => addEmptyRoom(floorUnderMouse()),
  t: () => addDoor(floorUnderMouse()),
  b: simulateVisit,
  v: skipHoldTime,
  a: simulateDeadDoorSensor,
};

const CONTROL_KEYS = {
  c: copyRoom,
  v: pasteRoom,
  z: undoLastStep,
};

function actionFor(event) {
  const hasControl = event.ctrlKey || event.metaKey;
  if (event.altKey || event.repeat) return null;
  if (event.shiftKey) return !hasControl && event.key === "Z" ? forgetHome : null;
  const letter = event.key.toLowerCase();
  return hasControl ? CONTROL_KEYS[letter] : (PLAIN_KEYS[event.key] ?? PLAIN_KEYS[letter]);
}

addEventListener("keydown", (event) => {
  if (event.defaultPrevented || isTyping() || drag) return;
  const action = actionFor(event);
  if (!action) return;
  event.preventDefault();
  action();
});
