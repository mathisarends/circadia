const HEADER_EVERY_MS = 80;
const CLOCK_EVERY_MS = 1000;

let headerDrawnAt = 0;

function fitStrip() {
  if (!embedded) stage.style.height = `${innerHeight}px`;
  if (!track.clientWidth) return;
  strip.width = track.clientWidth;
  strip.height = stage.clientHeight < 760 ? 122 : stage.clientWidth < 620 ? 136 : 156;
  strip.pixelRatio = Math.min(2, devicePixelRatio || 1);
  courseCanvas.width = strip.width * strip.pixelRatio;
  courseCanvas.height = strip.height * strip.pixelRatio;
  courseCanvas.style.height = `${strip.height}px`;
  stage.style.setProperty("--day-height", `${dayStripHeight()}px`);
  drawSky();
  refresh();
}

function updateStrip() {
  if (!stripNeedsDrawing || !strip.width) return;
  drawStrip();
  layoutStrip();
  stripNeedsDrawing = false;
  headerDrawnAt = 0;
}

function drawFrame() {
  const now = performance.now();
  advanceFilm(now);
  if (live.room && now > live.until) setLiveRoom(null);
  advanceVisit(now);
  switchOffEmptyRooms(now);
  if (view.previewTime === null && now - headerDrawnAt > CLOCK_EVERY_MS) stripNeedsDrawing = true;
  updateStrip();
  advanceScene(now);
  if (now - headerDrawnAt > HEADER_EVERY_MS) {
    headerDrawnAt = now;
    updateHeader();
    placeMarks();
  }
  requestAnimationFrame(drawFrame);
}

function start() {
  loadHome();
  view.room = hall();
  syncScene();
  renderTray();
  updatePlayButton();
  fitStrip();
  addEventListener("resize", fitStrip);
  new ResizeObserver(fitStrip).observe(track);
  requestAnimationFrame(drawFrame);
}

start();
