const LABEL_GAP = 4;

const metersText = (value) => value.toLocaleString("de", { maximumFractionDigits: 2 });

function roomSizeText(room) {
  if (room.shape) return `${metersText(roundToTenCentimeters(areaOf(room.shape)))} m²`;
  return `${metersText(room.width)} × ${metersText(room.depth)} m`;
}

function labelAnchor(room) {
  const [viewX, viewZ] = viewDirection();
  const freeWalls = wallsOf(room)
    .filter((wall) => !hasNeighbourBehind(room, wall))
    .map((wall) => ({ wall, facesViewer: -wall.nx * viewX - wall.nz * viewZ }))
    .sort((a, b) => b.facesViewer - a.facesViewer || b.wall.length - a.wall.length);
  const front = freeWalls.find(({ facesViewer }) => facesViewer > 0.5);
  const back = freeWalls.findLast(({ facesViewer }) => facesViewer < -0.5);
  const chosen = front ?? back ?? freeWalls[0];
  if (!chosen) {
    const area = mainRectangleOf(room);
    return { x: area.x + area.width / 2, z: area.z + area.depth / 2, side: "middle" };
  }
  const [x, z] = pointOnWall(chosen.wall, (chosen.wall.from + chosen.wall.to) / 2);
  return { x, z, side: chosen.facesViewer < 0 ? "above" : "below" };
}

const boxesTouch = (a, b) =>
  a.x < b.x + b.width + LABEL_GAP &&
  b.x < a.x + a.width + LABEL_GAP &&
  a.y < b.y + b.height + LABEL_GAP &&
  b.y < a.y + a.height + LABEL_GAP;

function moveBelowOthers(box, taken) {
  for (let round = 0; round < 4; round++) {
    const other = taken.find((candidate) => boxesTouch(box, candidate));
    if (!other) return;
    box.y = other.y + other.height + LABEL_GAP + 1;
  }
}

function placeLabelAtHome(room, label, taken) {
  const { offsetWidth: width, offsetHeight: height } = label;
  const { x, z, side } = labelAnchor(room);
  const [screenX, screenY] = projectToStage(x, side === "above" ? WALL_HEIGHT : 0, z);
  const offset = { above: -height - 6, below: 8, middle: -height / 2 }[side];
  const box = {
    x: clamp(screenX - width / 2, 10, viewport.width - width - 10),
    y: clamp(screenY + offset, 14, viewport.height - dayStripHeight() - height - 2),
    width,
    height,
  };
  moveBelowOthers(box, taken);
  taken.push(box);
  label.classList.toggle("flip", box.x + width + 50 > viewport.width);
  placeElement(label, box.x, box.y);
}

function placeLabelInMiddle(room, label) {
  const { offsetWidth: width, offsetHeight: height } = label;
  const [x, y] = projectToStage(room.x + room.width / 2, 0, room.z + room.depth / 2);
  const lowest = viewport.height - dayStripHeight() - height - 60;
  placeElement(
    label,
    clamp(x - width / 2, 10, viewport.width - width - 10),
    clamp(y - height / 2, 78, lowest),
  );
}

function placeRoomLabels() {
  const buttons = byId("changes");
  const taken = [];
  if (isHome() && buttons.offsetWidth)
    taken.push({
      x: buttons.offsetLeft,
      y: buttons.offsetTop,
      width: buttons.offsetWidth,
      height: buttons.offsetHeight,
    });
  for (const room of rooms) {
    const { label } = roomModels.get(room);
    const [name, , size] = label.children;
    const isShown = hasLanded() && (isHome() || room !== view.room);
    label.classList.toggle("off", !isShown);
    label.classList.toggle("dim", !isHome());
    label.tabIndex = isShown ? 0 : -1;
    if (!name.isContentEditable) setText(name, room.name);
    setText(size, drag?.room === room && drag.grip ? roomSizeText(room) : "");
    if (!isShown) continue;
    if (isHome()) placeLabelAtHome(room, label, taken);
    else placeLabelInMiddle(room, label);
  }
}

function sensorText(sensor, isAffected) {
  if (!isAffected) return `${sensor.name} ${sensor.battery} %`;
  return { dead: "Still seit gestern", waiting: "Geh einmal vorbei", fixed: "Wieder da" }[simulation.fault];
}

function placeSensorMarks() {
  for (const [sensor, entry] of sensorMarks) {
    const { mark } = entry;
    const [dot, card] = mark.children;
    const [text, batteryButton] = card.children;
    const isDead = Boolean(sensor.atDoor) && isDoorSensorDown();
    const isAffected = Boolean(sensor.atDoor) && simulation.fault !== "ok";
    const isShown = hasLanded() && (isHome() || roomOf(sensor) === view.room);
    mark.classList.toggle("off", !isShown);
    mark.classList.toggle("bad", isDead);
    mark.classList.toggle("open", isAffected && !isHome());
    dot.tabIndex = isShown ? 0 : -1;
    setText(text, sensorText(sensor, isAffected));
    batteryButton.hidden = simulation.fault !== "dead" || !isAffected || isHome();
    const [x, y] = projectToStage(sensor.x, sensor.y, sensor.z);
    placeElement(mark, x, y);
    card.style.setProperty("--shift", shiftIntoWidth(x, card.offsetWidth / 2 + 10, viewport.width));
  }
}

function updateLampKindButton(button, kind) {
  if (button.dataset.kind === kind) return;
  button.dataset.kind = kind;
  button.innerHTML = ICONS[kind];
  button.title = LAMP_KIND_TEXT[kind];
  button.setAttribute("aria-label", LAMP_KIND_TEXT[kind]);
}

function placeLampRing(lamp, { halo, kindButton }, x, y) {
  const isPulling = drag?.element === halo;
  const phase = isPulling ? schedule.draft[drag.phaseIndex] : shownPhase();
  halo.classList.toggle("low", y < 185);
  halo.style.setProperty("--shift", shiftIntoWidth(x, RING_NEEDS, viewport.width));
  updateRing(halo, {
    light: lampLight(roomOf(lamp).draft[phase.id], lamp),
    before: isPulling ? drag.was : null,
    axis: isPulling ? drag.axis : null,
    caption: `${lamp.name}, ${phase.name}`,
  });
  updateLampKindButton(kindButton, lamp.kind);
}

function placeLampMarks() {
  for (const [lamp, entry] of lampMarks) {
    const { grip, halo } = entry;
    const room = roomOf(lamp);
    const isChosen = lamp === view.lamp;
    const isShown = hasLanded() && (isHome() || room === view.room);
    const isOpen = isShown && (drag?.element === halo || (!drag && (isChosen || lamp === view.hoveredLamp)));
    const invitesTap =
      isShown && !isHome() && !hints.lampWasTapped && lamp === room.lamps[0] && simulation.fault === "ok";
    grip.classList.toggle("off", !isShown);
    grip.classList.toggle("chosen", isChosen);
    grip.classList.toggle("first", invitesTap);
    grip.tabIndex = isShown ? 0 : -1;
    halo.classList.toggle("off", !isShown);
    halo.classList.toggle("open", isOpen);
    halo.classList.toggle("chosen", isChosen);
    halo.classList.toggle("new", isOpen && !hints.lightWasChanged);
    if (!isShown) continue;
    const [x, y] = projectToStage(...lampShadePoint(lamp));
    const light = lampLight(room.draft[shownPhase().id], lamp);
    placeElement(grip, x, y);
    placeElement(halo, x, y);
    grip.setAttribute("aria-valuenow", Math.round(light.brightness));
    grip.setAttribute("aria-valuetext", lightText(light));
    if (isOpen) placeLampRing(lamp, entry, x, y);
  }
}

function doorEndsOnStage(door) {
  const half = door.width / 2;
  const [dx, dz] = door.horizontal ? [half, 0] : [0, half];
  return [projectToStage(door.x - dx, 0, door.z - dz), projectToStage(door.x + dx, 0, door.z + dz)];
}

function doorText(door) {
  const names = roomsBeside(door).map((room) => room.name);
  return names.length === 2 ? `Tür zwischen ${names[0]} und ${names[1]}` : `Tür von ${names[0]} nach draußen`;
}

function placeDoorMarks() {
  for (const [door, mark] of doorMarks) {
    const [bar, bin] = mark.children;
    const isShown = hasLanded() && isDoorShown(door);
    const [[ax, ay], [bx, by]] = doorEndsOnStage(door);
    const x = (ax + bx) / 2;
    mark.classList.toggle("off", !isShown);
    bar.tabIndex = isShown ? 0 : -1;
    bar.setAttribute("aria-label", doorText(door));
    bar.style.width = `${Math.hypot(bx - ax, by - ay).toFixed(1)}px`;
    bar.style.transform = `translate(-50%, -50%) rotate(${Math.atan2(by - ay, bx - ax).toFixed(4)}rad)`;
    const reach = Math.abs(bx - ax) / 2 + 8;
    bin.style.left = `${x + reach + 48 > viewport.width ? -reach - 38 : reach}px`;
    placeElement(mark, x, (ay + by) / 2);
  }
}

function placeMarks() {
  if (!viewport.width) return;
  placeRoomLabels();
  placeSensorMarks();
  placeLampMarks();
  placeDoorMarks();
}
