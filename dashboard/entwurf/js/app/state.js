const LIVE_LASTS_MS = 300000;

const view = {
  level: "home",
  room: null,
  lamp: null,
  hoveredLamp: null,
  phaseId: null,
  hoveredPhaseId: null,
  previewTime: null,
  film: null,
  returnedToNowAt: -Infinity,
};
const live = { room: null, until: 0 };
const hints = { lightWasChanged: false, lampWasTapped: false };
const undoSteps = [];

let stripNeedsDrawing = true;

const isHome = () => view.level === "home";
const shownTime = () => view.previewTime ?? clockNow();
const hasUnappliedChanges = () =>
  !same(schedule.applied, schedule.draft) || rooms.some((room) => !same(room.applied, room.draft));

function refresh() {
  stripNeedsDrawing = true;
  byId("undo").hidden = !undoSteps.length;
  byId("apply").hidden = !hasUnappliedChanges();
  wakeScene();
}

function undoLastStep() {
  undoSteps.pop()?.();
  if (view.lamp && !roomOf(view.lamp)) view.lamp = null;
  renderTray();
  refresh();
  saveHome();
}

function applyDraft() {
  schedule.applied = copy(schedule.draft);
  for (const room of rooms) room.applied = copy(room.draft);
  refresh();
  saveHome();
}
