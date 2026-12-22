const DRAG_STARTS_AFTER = 5;

let drag = null;

function pointInStage(event) {
  const box = stage.getBoundingClientRect();
  return { x: event.clientX - box.left, y: event.clientY - box.top };
}

const distanceBetween = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

function makeDraggable(element, { ignore, onPress, onStart, onMove, onEnd, onTap }) {
  let start = null;
  let moved = false;

  element.addEventListener("pointerdown", (event) => {
    if (event.button || (ignore && event.target.closest(ignore))) return;
    event.preventDefault();
    element.setPointerCapture(event.pointerId);
    start = pointInStage(event);
    moved = false;
    onPress?.();
  });

  element.addEventListener("pointermove", (event) => {
    if (!start) return;
    const point = pointInStage(event);
    if (!moved) {
      if (distanceBetween(point, start) < DRAG_STARTS_AFTER) return;
      moved = true;
      onStart(start, event);
    }
    onMove(point);
  });

  const release = (cancelled) => {
    if (!start) return;
    start = null;
    if (moved) onEnd(cancelled);
    else if (!cancelled) onTap();
  };
  element.addEventListener("pointerup", () => release(false));
  element.addEventListener("pointercancel", () => release(true));
}
