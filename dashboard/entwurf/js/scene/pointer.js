const WHEEL_PAUSE_MS = 900;
const WHEEL_NEEDS = 60;
const PINCH_NEEDS = 12;

const wheel = { usedAt: -Infinity, rolled: 0 };
let mousePoint = null;

function thingsUnderMouse() {
  const doorMatching = (selector) => [...doorMarks].find(([, mark]) => mark.matches(selector))?.[0];
  const [sensor] = [...sensorMarks].find(([, { mark }]) => mark.matches(":hover")) ?? [];
  const labelledRoom = rooms.find((room) => roomModels.get(room).label.matches(":hover"));
  return {
    device: view.hoveredLamp ?? sensor,
    door: doorMatching(":hover") ?? doorMatching(":focus-within"),
    room: labelledRoom ?? (mousePoint ? roomUnderPoint(mousePoint) : undefined),
  };
}

const floorUnderMouse = () => (mousePoint ? floorPointAt(mousePoint) : null);

function showGripsUnderMouse(point) {
  const grip = isHome() ? gripNear(point, MOUSE_REACH) : null;
  const room = grip?.room ?? (isHome() ? roomUnderPoint(point) : null);
  sceneCanvas.style.cursor = grip ? resizeCursor(grip) : room ? "move" : "";
  const gripName = grip ? `${grip.isCorner ? "corner" : "wall"} ${grip.index}` : "";
  const shown = room ? `${room.id} ${gripName}` : "";
  if (sceneCanvas.dataset.grip === shown) return;
  sceneCanvas.dataset.grip = shown;
  if (room) showRoomGrips(room, grip);
  else hideFloorLines();
}

function tapScene(event) {
  if (view.lamp || view.phaseId) {
    view.phaseId = null;
    chooseLamp(null);
    return;
  }
  const room = roomUnderPoint(pointInStage(event));
  if (room && (isHome() || room !== view.room)) showRoom(room);
  else if (!room && !isHome()) showHome();
}

function zoomByWheel(event) {
  if (embedded && !event.ctrlKey) return;
  event.preventDefault();
  const now = performance.now();
  if (drag || now - wheel.usedAt < WHEEL_PAUSE_MS) return;
  const isSameDirection = Math.sign(wheel.rolled) === Math.sign(event.deltaY);
  wheel.rolled = isSameDirection ? wheel.rolled + event.deltaY : event.deltaY;
  if (Math.abs(wheel.rolled) < (event.ctrlKey ? PINCH_NEEDS : WHEEL_NEEDS)) return;

  const zoomsIn = wheel.rolled < 0;
  const lamp = view.hoveredLamp;
  const room = lamp ? roomOf(lamp) : roomUnderPoint(pointInStage(event));
  wheel.rolled = 0;
  if (zoomsIn && isHome() && room) {
    showRoom(room);
    if (lamp) chooseLamp(lamp);
  } else if (!zoomsIn && !isHome()) showHome();
  else return;
  wheel.usedAt = now;
}

stage.addEventListener("wheel", zoomByWheel, { passive: false });
stage.addEventListener("pointermove", (event) => {
  if (event.pointerType !== "mouse") return;
  mousePoint = event.target.closest(".day, .top, .tray") ? null : pointInStage(event);
});
stage.addEventListener("pointerleave", () => {
  mousePoint = null;
});

sceneCanvas.addEventListener("contextmenu", (event) => event.preventDefault());
sceneCanvas.addEventListener("pointerdown", (event) => {
  document.activeElement?.blur();
  startPress(event, sceneCanvas);
});
sceneCanvas.addEventListener("pointermove", (event) => {
  if (press) continuePress(event, sceneCanvas);
  else if (event.pointerType === "mouse" && !drag) showGripsUnderMouse(pointInStage(event));
});
sceneCanvas.addEventListener("pointerleave", () => {
  if (drag || !sceneCanvas.dataset.grip) return;
  sceneCanvas.dataset.grip = "";
  hideFloorLines();
});
sceneCanvas.addEventListener("pointercancel", () => endPress(sceneCanvas, true));
sceneCanvas.addEventListener("pointerup", (event) => {
  if (endPress(sceneCanvas)) tapScene(event);
});
