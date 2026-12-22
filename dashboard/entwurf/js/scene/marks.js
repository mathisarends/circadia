const marks = byId("marks");
const HOVER_LINGERS = 180;
const LAMP_KIND_ORDER = ["ceiling", "table", "floor"];
const LAMP_KIND_TEXT = {
  ceiling: "Hängt an der Decke",
  table: "Steht auf einem Tisch",
  floor: "Steht auf dem Boden",
};

const lampMarks = new Map();
const sensorMarks = new Map();
const doorMarks = new Map();
let lampHoverTimer = 0;

function createMark(className) {
  const mark = document.createElement("div");
  mark.className = `mark ${className} off`;
  marks.append(mark);
  return mark;
}

const markOf = (device) => (isLamp(device) ? lampMarks.get(device)?.grip : sensorMarks.get(device)?.mark);

function createRoomLabel(room) {
  const label = createMark("room-label");
  label.innerHTML = `<b></b><button class="bin" tabindex="-1" aria-label="Raum entfernen" title="Raum entfernen">${ICONS.bin}</button><span></span>`;
  label.setAttribute("role", "button");
  label.title = "Umbenennen";
  const [name, bin] = label.children;
  bin.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    event.stopPropagation();
  });
  bin.addEventListener("mousedown", (event) => event.preventDefault());
  bin.addEventListener("click", () => {
    name.blur();
    removeRoom(room);
  });
  attachRoomPress(label, room);
  return label;
}

const labelNameOf = (room) => roomModels.get(room).label.firstElementChild;

function hoverLamp(lamp) {
  view.hoveredLamp = lamp;
  wakeScene();
}

function addLampMark(lamp) {
  const halo = createMark("halo");
  const grip = createMark("lamp");
  halo.innerHTML = `${RING_HTML}<button class="ring-button"></button>`;
  halo.lastElementChild.onclick = () => changeLampKind(lamp);
  grip.tabIndex = -1;
  grip.setAttribute("role", "slider");
  grip.setAttribute("aria-label", lamp.name);
  grip.setAttribute("aria-valuemin", 1);
  grip.setAttribute("aria-valuemax", 100);
  for (const element of [grip, halo]) {
    element.addEventListener("pointerenter", (event) => {
      if (event.pointerType !== "mouse" || drag) return;
      clearTimeout(lampHoverTimer);
      if (element === grip) hoverLamp(lamp);
    });
    element.addEventListener("pointerleave", () => {
      clearTimeout(lampHoverTimer);
      lampHoverTimer = setTimeout(() => hoverLamp(null), HOVER_LINGERS);
    });
  }
  attachRing(halo, { isOnLamp: true, target: () => ({ lamp, phaseIndex: shownPhaseIndex() }) });
  makeDeviceMovable(grip, lamp, () => {
    if (roomOf(lamp) === view.room && !isHome()) return chooseLamp(view.lamp === lamp ? null : lamp);
    showRoom(roomOf(lamp));
    chooseLamp(lamp);
  });
  lampMarks.set(lamp, { grip, halo, kindButton: halo.lastElementChild });
}

function addSensorMark(sensor) {
  const mark = createMark("sensor");
  mark.innerHTML = `<button aria-label="${sensor.name}"></button><div class="card"><span></span><button hidden>Batterie gewechselt</button></div>`;
  const entry = { mark, isHovered: false, eyeColor: SENSOR_COLOR };
  mark.querySelector(".card button").onclick = () => {
    simulation.fault = "waiting";
  };
  const setHovered = (isHovered) => {
    entry.isHovered = isHovered;
    updateSensorFields();
  };
  mark.addEventListener("pointerenter", () => setHovered(true));
  mark.addEventListener("pointerleave", () => setHovered(false));
  makeDeviceMovable(mark, sensor, () => {
    if (isHome()) showRoom(roomOf(sensor));
  });
  sensorMarks.set(sensor, entry);
}

function addDoorMark(door) {
  const mark = createMark("door");
  mark.innerHTML = `<button class="door-bar" title="Ziehen verschiebt die Tür"></button><button class="bin" tabindex="-1" aria-label="Tür entfernen" title="Tür entfernen">${ICONS.bin}</button>`;
  const [bar, bin] = mark.children;
  bin.addEventListener("pointerdown", (event) => event.preventDefault());
  bin.addEventListener("click", () => removeDoor(door));
  makeDoorMovable(bar, door);
  doorMarks.set(door, mark);
}

function removeLampMark(lamp) {
  const { grip, halo } = lampMarks.get(lamp);
  grip.remove();
  halo.remove();
  lampMarks.delete(lamp);
}

function removeSensorMark(sensor) {
  sensorMarks.get(sensor).mark.remove();
  sensorMarks.delete(sensor);
}

function removeDoorMark(door) {
  doorMarks.get(door).remove();
  doorMarks.delete(door);
}

function highlightDoorsOf(room) {
  for (const [door, mark] of doorMarks)
    mark.classList.toggle("near", Boolean(room) && roomsBeside(door).includes(room));
}
