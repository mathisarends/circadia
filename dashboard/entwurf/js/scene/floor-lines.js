const LINE_COUNT = 48;
const KNOB_COUNT = 24;

const floorLines = Array.from({ length: LINE_COUNT }, () =>
  createFloorMark(new THREE.BoxGeometry(1, 1, 1), "#ffcf8f", 5),
);
const floorKnobs = Array.from({ length: KNOB_COUNT }, () => {
  const knob = createFloorMark(new THREE.CircleGeometry(1, 28), "#ffffff", 6);
  knob.rotation.x = -Math.PI / 2;
  knob.position.y = 0.03;
  return knob;
});

function createFloorMark(geometry, color, renderOrder) {
  const mark = new THREE.Mesh(geometry, flat({ color, depthTest: false, transparent: true }));
  mark.visible = false;
  mark.renderOrder = renderOrder;
  overlay.add(mark);
  return mark;
}

function showFloorLines(lines, knobs = []) {
  floorLines.forEach((mesh, index) => {
    const line = lines[index];
    mesh.visible = Boolean(line);
    if (!line) return;
    const { ends, thickness = 0.04, opacity = 1 } = line;
    const [x0, z0, x1, z1] = ends;
    mesh.material.opacity = opacity;
    mesh.position.set((x0 + x1) / 2, 0.02, (z0 + z1) / 2);
    mesh.scale.set(Math.max(thickness, Math.abs(x1 - x0)), 0.02, Math.max(thickness, Math.abs(z1 - z0)));
  });
  floorKnobs.forEach((mesh, index) => {
    const knob = knobs[index];
    mesh.visible = Boolean(knob);
    if (!knob) return;
    mesh.position.x = knob.x;
    mesh.position.z = knob.z;
    mesh.scale.setScalar(knob.size);
  });
  wakeScene();
}

function hideFloorLines() {
  showFloorLines([]);
  highlightDoorsOf(null);
}

function showRoomGrips(room, grip = null) {
  const knobSize = isHome() ? clamp(cameraPose.distance * 0.0042, 0.04, 0.12) : 0.05;
  const lines = wallsOf(room).map((wall) => {
    const isHeld = grip && !grip.isCorner && grip.index === wall.index;
    return { ends: wallEnds(wall), thickness: isHeld ? 0.07 : 0.025, opacity: isHeld ? 1 : 0.75 };
  });
  const knobs = placedOutlineOf(room).map(([x, z], index) => ({
    x,
    z,
    size: knobSize * (grip?.isCorner && grip.index === index ? 1.7 : 1),
  }));
  showFloorLines(lines, knobs);
  highlightDoorsOf(room);
}

function showAlignment(room) {
  const otherWalls = rooms.filter((other) => other !== room).flatMap(wallsOf);
  const lines = wallsOf(room).flatMap((wall) => {
    const aligned = otherWalls.filter((other) => sharesLine(other, wall));
    if (!aligned.length) return [];
    const from = Math.min(wall.from, ...aligned.map((other) => other.from));
    const to = Math.max(wall.to, ...aligned.map((other) => other.to));
    return [{ ends: wallEnds({ ...wall, from, to }) }];
  });
  showFloorLines(lines);
}

function showDoorSpots(spots) {
  showFloorLines(spots.map((spot) => ({ ends: wallEnds(spot), thickness: 0.05, opacity: 0.55 })));
}

function flashRoom(room) {
  showRoomGrips(room);
  setTimeout(() => {
    if (!drag) hideFloorLines();
  }, 420);
}
