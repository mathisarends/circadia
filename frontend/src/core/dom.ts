export const prefersLessMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

export function blurFocusedElement() {
  let focused = document.activeElement;
  while (focused?.shadowRoot?.activeElement) focused = focused.shadowRoot.activeElement;
  if (focused instanceof HTMLElement) focused.blur();
}

export function shiftIntoWidth(x: number, halfWidth: number, width: number) {
  if (x < halfWidth) return halfWidth - x;
  if (x > width - halfWidth) return width - halfWidth - x;
  return 0;
}

export const translate = (x: number, y: number) => `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
