const LONGEST_NAME = 28;

function editName(element, name, save) {
  if (element.isContentEditable) return;
  element.contentEditable = "plaintext-only";
  element.classList.add("typing");
  element.textContent = name;
  element.focus();
  getSelection().selectAllChildren(element);

  const finish = (isAccepted) => {
    if (!element.isContentEditable) return;
    const typed = element.textContent.replace(/\s+/g, " ").trim().slice(0, LONGEST_NAME);
    element.contentEditable = "false";
    element.classList.remove("typing");
    getSelection().removeAllRanges();
    element.textContent = name;
    if (isAccepted && typed && typed !== name) save(typed);
    element.blur();
    refresh();
  };
  element.onblur = () => finish(true);
  element.onkeydown = (event) => {
    if (!element.isContentEditable) return;
    event.stopPropagation();
    if (event.key === "Enter") {
      event.preventDefault();
      finish(true);
    } else if (event.key === "Escape") finish(false);
  };
}

function renameRoom(room, name) {
  room.name = name;
  saveHome();
}

function nameRoomOnLabel(room) {
  const label = labelNameOf(room);
  editName(label, room.name, (name) => renameRoom(room, name));
  showRoomGrips(room);
  label.addEventListener(
    "blur",
    () => {
      if (!drag) hideFloorLines();
    },
    { once: true },
  );
}

function nameShownRoom() {
  const { room } = view;
  editName(byId("name"), room.name, (name) => renameRoom(room, name));
}
