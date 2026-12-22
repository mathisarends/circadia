const byId = (id) => document.getElementById(id);
const stage = byId("stage");
const embedded = Boolean(getComputedStyle(document.documentElement).getPropertyValue("--background").trim());
const prefersLessMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const copy = (value) => JSON.parse(JSON.stringify(value));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const sum = (numbers) => numbers.reduce((total, number) => total + number, 0);
const newId = (prefix) => `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;

const pick = (source, keys) =>
  Object.fromEntries(keys.filter((key) => source[key] !== undefined).map((key) => [key, source[key]]));

function replaceAll(list, items) {
  list.splice(0, list.length, ...items);
}

function removeFrom(list, item) {
  const index = list.indexOf(item);
  if (index >= 0) list.splice(index, 1);
}

function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

function placeElement(element, x, y) {
  element.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
}

const isTyping = () => Boolean(document.activeElement?.isContentEditable);
