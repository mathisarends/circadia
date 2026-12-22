const tray = byId("tray");
const dropzone = byId("dropzone");

function openDropzone(text) {
  setText(dropzone, text);
  tray.classList.add("carry");
}

function closeDropzone() {
  tray.classList.remove("carry", "over");
}

function updateDropzone(point) {
  const zone = dropzone.getBoundingClientRect();
  const box = stage.getBoundingClientRect();
  const x = point.x + box.left;
  const y = point.y + box.top;
  drag.isOut = x > zone.left && x < zone.right && y > zone.top && y < zone.bottom;
  tray.classList.toggle("over", drag.isOut);
}

function addTrayButton({ iconName, text, className = "", onStart, onMove, onEnd, onTap }) {
  const button = document.createElement("button");
  button.className = `pill ${className}`;
  button.innerHTML = `${ICONS[iconName]}<span></span>`;
  button.lastElementChild.textContent = text;
  button.setAttribute("aria-label", `${text} hinzufügen`);
  makeDraggable(button, {
    onStart: (start, event) => onStart(start, event, button),
    onMove,
    onEnd,
    onTap,
  });
  button.addEventListener("click", (event) => {
    const isFromKeyboard = event.detail === 0;
    if (isFromKeyboard) onTap();
  });
  tray.append(button);
}

function addSpareDeviceButton(device) {
  addTrayButton({
    iconName: device.kind ?? "sensor",
    text: device.name,
    onStart: (start, _, button) => {
      const undo = undoForDevice(device);
      placeSpareDevice(device);
      const offset = isLamp(device) ? offsetFromShade(device) : { x: 0, y: 0 };
      pickUpDevice(device, button, start, offset, { undo, isNew: true });
    },
    onMove: dragDevice,
    onEnd: putDownDevice,
    onTap: () => {
      undoSteps.push(undoForDevice(device));
      placeSpareDevice(device);
      blinkDevice(device);
      finishArranging();
    },
  });
}

function addDoorButton() {
  addTrayButton({
    iconName: "door",
    text: "Tür",
    className: "door-button",
    onStart: (start) => {
      const undo = rememberHome();
      const [x, z] = floorPointAt(start);
      const place = nearestDoorPlace(reachableDoorSpots(), { x, z });
      if (!place) return;
      const door = { id: newId("tuer"), ...place };
      doors.push(door);
      syncScene();
      takeDoor(door, start, { undo, isNew: true });
    },
    onMove: (point) => {
      if (drag?.kind === "door") dragDoor(point);
    },
    onEnd: (cancelled) => {
      if (drag?.kind === "door") letDoorGo(cancelled);
    },
    onTap: () => addDoor(),
  });
}

function addRoomButton() {
  addTrayButton({
    iconName: "room",
    text: "Raum",
    className: "room-button",
    onStart: (start, event) => bringRoom(newRoom(), start, event.pointerType === "mouse"),
    onMove: dragRoom,
    onEnd: letRoomGo,
    onTap: () => addEmptyRoom(),
  });
}

function renderTray() {
  for (const button of tray.querySelectorAll(".pill")) button.remove();
  for (const device of spare) addSpareDeviceButton(device);
  addDoorButton();
  addRoomButton();
}
