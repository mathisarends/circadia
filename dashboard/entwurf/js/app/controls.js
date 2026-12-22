function keepFocusWhilePressed(button) {
  for (const type of ["pointerdown", "mousedown"])
    button.addEventListener(type, (event) => event.preventDefault());
}

byId("scrub").addEventListener("input", (event) => showTime(timeInStrip(event.target.valueAsNumber)));
byId("now").onclick = returnToNow;
byId("play").onclick = () => (view.film ? stopFilm() : startFilm());
byId("split").onclick = splitPhase;
byId("back").onclick = showHome;
byId("live").onclick = () => setLiveRoom(live.room === view.room ? null : view.room);
byId("apply").onclick = applyDraft;
byId("undo").onclick = undoLastStep;
byId("name").onclick = byId("rename").onclick = nameShownRoom;
byId("remove").onclick = () => {
  byId("name").blur();
  removeRoom(view.room);
};
keepFocusWhilePressed(byId("remove"));
