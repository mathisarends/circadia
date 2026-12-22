const RING_RADIUS = 62;
const RING_HALF_HEIGHT = 54;
const RING_BOX = 156;
const RING_INNER_EDGE = 38;
const GRAB_DISTANCE = 16;
const RING_AXES = [
  { axis: "brightness", side: -1 },
  { axis: "warmth", side: 1 },
];

const SUN_GLYPH =
  '<circle r="2.800"/><path d="M0-7v1.600M0 5.400V7M-7 0h1.600M5.400 0H7M-5-5l1.200 1.200M3.800 3.800 5 5M-5 5l1.200-1.200M3.800-3.800 5-5"/>';
const FLAME_GLYPH =
  '<path d="M.3-7C1-4.200 4.200-3 4.200.8a4.200 4.200 0 0 1-8.400 0c0-1.800.9-2.800 1.700-3.600.3 1 .8 1.400 1.300 1.400C-1.600-3.600-.9-5.600.3-7Z"/>';

function ringPoint(side, value) {
  const y = RING_HALF_HEIGHT - (2 * RING_HALF_HEIGHT * value) / 100;
  return [side * Math.sqrt(RING_RADIUS ** 2 - y ** 2), y].map((number) => number.toFixed(1));
}

function ringArc(side, value) {
  const sweep = side < 0 ? 1 : 0;
  return `M${ringPoint(side, 0).join(" ")}A${RING_RADIUS} ${RING_RADIUS} 0 0 ${sweep} ${ringPoint(side, value).join(" ")}`;
}

const RING_HTML = `
  <svg class="ring" viewBox="-80 -80 160 160" aria-hidden="true">
    <path class="ring-back" d="${ringArc(-1, 100)}"/>
    <path class="ring-back" d="${ringArc(1, 100)}"/>
    <path class="ring-rail" d="${ringArc(-1, 100)}"/>
    <path class="ring-fill"/>
    <path class="ring-warmth" stroke="url(#warmth)" d="${ringArc(1, 100)}"/>
    <circle class="ring-was" data-axis="brightness" r="2.800"/>
    <circle class="ring-was" data-axis="warmth" r="2.800"/>
    <g class="knob" data-axis="brightness"><circle r="13"/>${SUN_GLYPH}</g>
    <g class="knob" data-axis="warmth"><circle r="13"/>${FLAME_GLYPH}</g>
  </svg>
  <div class="ring-text"><small></small><b data-axis="brightness"></b><b data-axis="warmth"></b></div>`;

function updateRing(halo, { light, before, axis, caption }) {
  halo.style.setProperty("--light", lampColor(light.warmth));
  halo.dataset.axis = axis ?? "";
  halo.querySelector(".ring-fill").setAttribute("d", ringArc(-1, light.brightness));
  for (const { axis: name, side } of RING_AXES) {
    const knob = halo.querySelector(`.knob[data-axis="${name}"]`);
    const origin = halo.querySelector(`.ring-was[data-axis="${name}"]`);
    knob.setAttribute("transform", `translate(${ringPoint(side, light[name]).join(" ")})`);
    origin.style.display = before && axis === name ? "" : "none";
    if (before) origin.setAttribute("transform", `translate(${ringPoint(side, before[name]).join(" ")})`);
  }
  setText(halo.querySelector("small"), caption);
  setText(halo.querySelector('b[data-axis="brightness"]'), `${Math.round(light.brightness)} %`);
  setText(halo.querySelector('b[data-axis="warmth"]'), warmthWord(light.warmth));
}

function readRing(halo, event) {
  const box = halo.getBoundingClientRect();
  const scale = box.width / RING_BOX;
  const x = (event.clientX - box.left - box.width / 2) / scale;
  const y = (event.clientY - box.top - box.height / 2) / scale;
  return {
    axis: x < 0 ? "brightness" : "warmth",
    fromCenter: Math.hypot(x, y),
    value: clamp(50 - (y / RING_HALF_HEIGHT) * 50, -20, 120),
  };
}

function attachRing(halo, { isOnLamp, target }) {
  const follow = (event) => {
    const goal = clamp(readRing(halo, event).value - drag.grabbedOffset, 0, 100);
    const step = goal - drag.was[drag.axis];
    if (!drag.changed && Math.abs(step) < 0.5) return;
    dragLight(drag.axis === "brightness" ? step : 0, drag.axis === "warmth" ? step : 0);
  };

  halo.addEventListener("pointerdown", (event) => {
    if (event.target.closest("button")) return;
    event.preventDefault();
    event.stopPropagation();
    const { axis, fromCenter, value } = readRing(halo, event);
    if (event.button || fromCenter < RING_INNER_EDGE) return;
    const { lamp, phaseIndex } = target();
    stopFilm();
    halo.setPointerCapture(event.pointerId);
    drag = {
      ...lightDrag(lamp, phaseIndex, axis),
      element: halo,
      isOnLamp,
      isOnStrip: !isOnLamp,
      ringY: isOnLamp ? 0 : yOfBrightness(phaseLight(phaseIndex).brightness),
      undo: rememberLight(),
    };
    const offset = value - drag.was[axis];
    drag.grabbedOffset = Math.abs(offset) < GRAB_DISTANCE ? offset : 0;
    follow(event);
    refresh();
  });
  halo.addEventListener("pointermove", (event) => {
    if (drag?.element === halo) follow(event);
  });
  for (const type of ["pointerup", "pointercancel"])
    halo.addEventListener(type, () => {
      if (drag?.element === halo) finishCourseDrag(type === "pointercancel");
    });
}
