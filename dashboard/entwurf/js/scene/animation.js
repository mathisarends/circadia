const BLINK_LASTS_MS = 1700;
const SETTLED = 0.01;

let lastTickAt = performance.now();
let lastShownTime = -1;
let shadowsAreReady = false;

const lampStrength = (brightness) => (brightness <= 0 ? 0 : 0.03 + 0.97 * Math.pow(brightness / 100, 1.05));

function approach(current, goal, share, closeEnough) {
  if (Math.abs(goal - current) <= closeEnough) return current;
  wakeScene();
  return current + (goal - current) * (prefersLessMotion ? 1 : share);
}

function fadeLamp(model, target, seconds) {
  const { shown } = model;
  const before = shown.brightness + shown.warmth;
  const goal = target.on ? target.brightness : 0;
  const isLightsOut =
    view.previewTime === null &&
    goal === 0 &&
    shown.brightness > 0 &&
    performance.now() - view.returnedToNowAt > 600;
  if (isLightsOut && !prefersLessMotion)
    shown.brightness = Math.max(0, shown.brightness - Math.max(shown.brightness, 12) * seconds * 1.4);
  else {
    const share = prefersLessMotion ? 1 : shadowsAreReady ? 0.3 : 0.06;
    shown.brightness += (goal - shown.brightness) * share;
  }
  if (goal > 0) shown.warmth += (target.warmth - shown.warmth) * (prefersLessMotion ? 1 : 0.3);
  if (Math.abs(goal - shown.brightness) < 0.05) shown.brightness = goal;
  if (Math.abs(before - shown.brightness - shown.warmth) > SETTLED) wakeScene();
}

function fadeRoomLight(room, isRisen, seconds) {
  const models = lampModelsIn(room);
  for (const model of models) {
    const light = picturedLight(room, model.lamp);
    fadeLamp(model, { ...light, on: light.on && isRisen }, seconds);
  }
  roomModels.get(room).glow = models.length
    ? averageLight(models.map(({ shown }) => shown))
    : { brightness: 0, warmth: 0 };
}

function moveRoom(room, isRisen) {
  const model = roomModels.get(room);
  const isHidden = !isRisen || (!isHome() && room !== view.room) || (drag?.room === room && drag.isOut);
  const goal = isHidden ? 1 : 0;
  if (model.sunken !== goal) {
    if (!isHidden && model.sunken < 0.02) refreshShadows(room);
    const isClose = Math.abs(goal - model.sunken) < 0.005;
    model.sunken =
      isClose || prefersLessMotion
        ? goal
        : model.sunken + (goal - model.sunken) * (shadowsAreReady ? 0.13 : 0.075);
    wakeScene();
  }
  model.contents.scale.y = 1 - 0.97 * model.sunken;
  model.contents.visible = model.sunken < 0.98;
}

function moveWalls(room) {
  const { walls, sunken } = roomModels.get(room);
  const [viewX, viewZ] = viewDirection();
  const isEmptyAtHome = isHome() && !room.lamps.length;
  for (const wall of walls) {
    const { outwardX, outwardZ, isShared } = wall.userData;
    const blocksView = outwardX * viewX + outwardZ * viewZ > 0.2;
    const height = blocksView || (isShared && isEmptyAtHome) ? CUT_WALL_HEIGHT : WALL_HEIGHT;
    const goal = Math.max(0.03, height * (1 - 0.95 * sunken));
    wall.scale.y = approach(wall.scale.y, goal, 0.16, 0.004);
  }
}

function showPlacingGrid(room) {
  const { grid } = roomModels.get(room);
  const isPlacingHere = drag?.kind === "device" && roomOf(drag.device) === room;
  grid.material.opacity = approach(grid.material.opacity, isPlacingHere ? 0.34 : 0, 0.16, 0.004);
  grid.visible = grid.material.opacity > 0.01;
}

function paintLamp(model, daylight, sunken, now) {
  const { shown, light, shade, glow, look } = model;
  const color = threeColor(colorAt(LAMP_COLORS, shown.warmth));
  const blink = (now - model.blinkedAt) / BLINK_LASTS_MS;
  let strength = lampStrength(shown.brightness);
  if (blink < 1) {
    strength = 0.04 + 0.96 * Math.abs(Math.cos(blink * 3 * Math.PI));
    wakeScene();
  }
  model.lifted = approach(model.lifted, drag?.device === model.lamp ? 1 : 0, 0.25, SETTLED);
  light.color.copy(color).lerp(WHITE, 0.2);
  light.intensity = look.maxIntensity * strength * (1 - 0.96 * sunken);
  shade.scale.setScalar(1 + 0.22 * model.lifted);
  if (strength > 0)
    shade.material.color
      .copy(color)
      .lerp(WHITE, 0.45)
      .multiplyScalar(0.62 + 0.38 * Math.sqrt(strength));
  else shade.material.color.setScalar(0.12 + 0.4 * daylight);
  glow.scale.setScalar(look.glowSize * (0.6 + 0.6 * Math.sqrt(strength)) * (1 + 0.3 * model.lifted));
  glow.material.color.copy(color);
  glow.material.opacity = Math.pow(strength, 0.45) * 0.62 * (1 - sunken);
}

function paintRoom(room, now) {
  const { glow, sunken, daylight } = roomModels.get(room);
  const day = daylightAt(shownTime());
  const isArranging = ["device", "room", "door"].includes(drag?.kind);
  const helpLight = isArranging ? 0.7 : room.lamps.length ? 0 : 0.6;
  const softColor = threeColor(colorAt(LAMP_COLORS, glow.warmth)).lerp(WHITE, 0.2);
  daylight.intensity =
    (0.45 + 2 * day + helpLight) * (1 - 0.72 * sunken) +
    0.55 * sunken * Math.sqrt(lampStrength(glow.brightness));
  daylight.color.set(day > 0.5 ? "#e6eeff" : "#8fa0dc").lerp(softColor, sunken * 0.8);
  for (const model of lampModelsIn(room)) paintLamp(model, day, sunken, now);
  for (const sensor of room.sensors) {
    const isDead = sensor.atDoor && isDoorSensorDown();
    sensorModels.get(sensor).eye.material.color.set(isDead ? "#ff8a3c" : SENSOR_COLOR);
    updateWallPieceBehind(room, sensor);
  }
}

function paintDoors() {
  for (const [door, sill] of doorModels) {
    const [room] = roomsBeside(door);
    const shownRoom = isHome() ? room : view.room;
    sill.visible = isDoorShown(door) && roomModels.get(shownRoom).sunken < 0.5;
    sill.material.opacity = 0.3 + 0.35 * daylightAt(shownTime());
  }
}

function castFirstShadows(now) {
  if (shadowsAreReady) return;
  const isUp = rooms.every((room) => {
    const { sunken, risesAt } = roomModels.get(room);
    return now > risesAt && (sunken === 0 || (!isHome() && room !== view.room));
  });
  if (!isUp) return;
  shadowsAreReady = true;
  for (const room of rooms) refreshShadows(room);
  wakeScene();
}

function showPeople() {
  const isResidentShown = roomModels.get(resident.room).sunken < 0.5;
  if (resident.figure.visible !== isResidentShown) {
    resident.figure.visible = isResidentShown;
    wakeScene();
  }
  if (visitor.figure.visible && !simulation.arrival && !hall().on) {
    visitor.figure.visible = false;
    wakeScene();
  }
}

function drawScene() {
  aimCamera({ ...cameraPose, azimuth: cameraPose.azimuth + cameraTurn });
  renderer.clear();
  for (const room of rooms) renderer.render(roomModels.get(room).scene, camera);
  renderer.render(overlay, camera);
  placeMarks();
}

function advanceScene(now) {
  const seconds = Math.min(0.05, (now - lastTickAt) / 1000);
  lastTickAt = now;
  measureViewport();
  if (!viewport.width) return;
  advanceFlight(seconds);
  walk(visitor, seconds);
  if (Math.abs(shownTime() - lastShownTime) > 0.5) {
    lastShownTime = shownTime();
    wakeScene();
  }
  for (const room of rooms) {
    const isRisen = now > roomModels.get(room).risesAt;
    fadeRoomLight(room, isRisen, seconds);
    moveRoom(room, isRisen);
    moveWalls(room);
    showPlacingGrid(room);
    paintRoom(room, now);
  }
  paintDoors();
  castFirstShadows(now);
  showPeople();
  advancePulses(now);
  if (!sceneNeedsDrawing) return;
  sceneNeedsDrawing = false;
  drawScene();
}
