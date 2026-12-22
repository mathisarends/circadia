const FILM_LASTS_MS = 30000;

function setLiveRoom(room) {
  if (live.room !== room) {
    live.room = room;
    stripNeedsDrawing = true;
  }
  live.until = performance.now() + LIVE_LASTS_MS;
}

function chooseLamp(lamp) {
  view.lamp = lamp;
  if (lamp) {
    hints.lampWasTapped = true;
    view.phaseId = null;
  }
  stripNeedsDrawing = true;
  wakeScene();
}

function showLevel(level, room = view.room) {
  if (level === "home" || room !== view.room) setLiveRoom(null);
  Object.assign(view, { level, room, hoveredLamp: null, phaseId: null });
  stage.classList.toggle("home", level === "home");
  stage.classList.toggle("room", level === "room");
  marks.classList.remove("busy");
  drag = null;
  chooseLamp(null);
  refresh();
  updateSensorFields();
  flyToView();
}

const showHome = () => showLevel("home");
const showRoom = (room) => showLevel("room", room);

function showTime(time) {
  stopFilm();
  view.previewTime = clamp(Math.round(wrapMinutes(time)), 0, DAY_MINUTES - 1);
  live.until = performance.now() + LIVE_LASTS_MS;
  stripNeedsDrawing = true;
}

function returnToNow() {
  stopFilm();
  if (view.previewTime !== null) view.returnedToNowAt = performance.now();
  view.previewTime = null;
  stripNeedsDrawing = true;
}

function startFilm() {
  view.film = { startedAt: performance.now(), fromTime: shownTime() };
  chooseLamp(null);
  view.phaseId = null;
  updatePlayButton();
}

function stopFilm() {
  if (!view.film) return;
  view.film = null;
  updatePlayButton();
}

function advanceFilm(now) {
  if (!view.film) return;
  const share = (now - view.film.startedAt) / FILM_LASTS_MS;
  live.until = now + LIVE_LASTS_MS;
  if (share >= 1) return returnToNow();
  view.previewTime = wrapMinutes(view.film.fromTime + share * DAY_MINUTES);
  stripNeedsDrawing = true;
}

function updatePlayButton() {
  const button = byId("play");
  button.innerHTML = view.film ? ICONS.pause : ICONS.play;
  button.setAttribute("aria-label", view.film ? "Anhalten" : "Den Tag abspielen");
}
