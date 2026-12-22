import { spawn } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const CHROME = process.env.CHROME ?? "C:/Program Files/Google/Chrome/Application/chrome.exe";
const DRAG_STEPS = 16;
const KEY_CODES = { Enter: 13, Escape: 27, Delete: 46, F2: 113, ArrowLeft: 37, ArrowRight: 39 };
const CONTROL = 2;

const PAGE_HELPERS = `
  window.room = (id) => rooms.find((candidate) => candidate.id === id);
  window.floorOf = (id) => pick(room(id), ["x", "z", "width", "depth"]);
  window.deviceById = (id) => [...rooms.flatMap(devicesOf), ...spare].find((device) => device.id === id);
  window.doorById = (id) => doors.find((door) => door.id === id);
  window.noOverlap = () => rooms.every((a) => rooms.every((b) => a === b || !roomsOverlap(a, b)));
  window.doorsFit = () => doors.every((door) => {
    const beside = roomsBeside(door);
    const others = doors.filter((other) => other !== door);
    return beside.length > 0 && doorSpots(others).some((spot) =>
      sharesLine(spot, doorLine(door)) &&
      positionAlongWall(door) - door.width / 2 >= spot.from - 0.002 &&
      positionAlongWall(door) + door.width / 2 <= spot.to + 0.002);
  });
  1`;

export const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

async function connect(profile) {
  for (let attempt = 0; attempt < 80; attempt++) {
    await sleep(200);
    try {
      const [port] = readFileSync(join(profile, "DevToolsActivePort"), "utf8").split("\n");
      const targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
      const page = targets.find((target) => target.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch {
      continue;
    }
  }
  throw new Error("Chrome startet nicht");
}

export async function openDraft({
  name,
  size: [width, height],
  finger = false,
  file = "../index.html",
  isBundle = false,
}) {
  const profile = join(tmpdir(), `circadia-draft-${name}-${Date.now()}`);
  const shots = join(here, "output", "shots");
  mkdirSync(shots, { recursive: true });
  const chrome = spawn(
    CHROME,
    [
      "--headless=new",
      "--remote-debugging-port=0",
      `--user-data-dir=${profile}`,
      "--no-first-run",
      "--disable-background-networking",
      "--disable-component-update",
      "--disable-sync",
      "--use-angle=d3d11",
      "--ignore-gpu-blocklist",
      "--disable-background-timer-throttling",
      "--disable-renderer-backgrounding",
      `--window-size=${width},${height}`,
      "about:blank",
    ],
    { stdio: "ignore" },
  );
  const socket = new WebSocket(await connect(profile));
  await new Promise((opened) => (socket.onopen = opened));

  const waiting = new Map();
  const errors = [];
  let lastId = 0;
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      waiting.get(message.id)(message);
      waiting.delete(message.id);
    } else if (message.method === "Runtime.exceptionThrown") {
      const { exception, text } = message.params.exceptionDetails;
      errors.push(exception?.description ?? text);
    } else if (message.method === "Runtime.consoleAPICalled" && message.params.type === "error")
      errors.push(message.params.args.map((argument) => argument.value ?? argument.description).join(" "));
  };
  const send = (method, params = {}) =>
    new Promise((answered) => {
      waiting.set(++lastId, answered);
      socket.send(JSON.stringify({ id: lastId, method, params }));
    });

  const js = async (code) => {
    const { result, error } = await send("Runtime.evaluate", {
      expression: code,
      awaitPromise: true,
      returnByValue: true,
    });
    if (error) throw new Error(`${code}: ${error.message}`);
    if (result.exceptionDetails)
      throw new Error(`${code}: ${result.exceptionDetails.exception?.description}`);
    return result.result.value;
  };

  const mouse = (type, x, y, buttons = 0) =>
    send("Input.dispatchMouseEvent", {
      type,
      x,
      y,
      button: type === "mouseMoved" && !buttons ? "none" : "left",
      buttons: type === "mousePressed" ? 1 : buttons,
      clickCount: 1,
    });
  const touch = (type, x, y) =>
    send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y }] });

  const hover = async ([x, y], pause = 250) => {
    await mouse("mouseMoved", x, y);
    await sleep(pause);
  };
  const click = async ([x, y]) => {
    if (finger) await touch("touchStart", x, y);
    else {
      await mouse("mouseMoved", x, y);
      await mouse("mousePressed", x, y);
    }
    await sleep(40);
    if (finger) await touch("touchEnd");
    else await mouse("mouseReleased", x, y);
    await sleep(200);
  };
  const drag = async ([x, y], [dx, dy], whileHeld) => {
    if (finger) await touch("touchStart", x, y);
    else {
      await mouse("mouseMoved", x, y);
      await sleep(60);
      await mouse("mousePressed", x, y);
    }
    for (let step = 1; step <= DRAG_STEPS; step++) {
      const to = [x + (dx * step) / DRAG_STEPS, y + (dy * step) / DRAG_STEPS];
      if (finger) await touch("touchMove", ...to);
      else await mouse("mouseMoved", ...to, 1);
      await sleep(16);
    }
    await sleep(140);
    if (whileHeld) await whileHeld();
    if (finger) await touch("touchEnd");
    else await mouse("mouseReleased", x + dx, y + dy);
    await sleep(220);
  };
  const dragTo = ([x, y], [toX, toY], whileHeld) => drag([x, y], [toX - x, toY - y], whileHeld);

  const press = async (key, { control = false } = {}) => {
    const code = key.length === 1 ? `Key${key.toUpperCase()}` : key;
    const windowsVirtualKeyCode = key.length === 1 ? key.toUpperCase().charCodeAt(0) : KEY_CODES[key];
    const event = { key, code, windowsVirtualKeyCode, modifiers: control ? CONTROL : 0 };
    await send("Input.dispatchKeyEvent", { type: "rawKeyDown", ...event });
    await send("Input.dispatchKeyEvent", { type: "keyUp", ...event });
    await sleep(120);
  };
  const type = async (text) => {
    await send("Input.insertText", { text });
    await press("Enter");
  };

  const shot = async (label) => {
    const { result } = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(shots, `${name}-${label}.png`), Buffer.from(result.data, "base64"));
  };
  const resize = async (toWidth, toHeight) => {
    await send("Emulation.setDeviceMetricsOverride", {
      width: toWidth,
      height: toHeight,
      deviceScaleFactor: finger ? 2 : 1,
      mobile: finger,
    });
    await sleep(500);
  };

  const middleOf = (code) =>
    js(`(() => {
      const box = (${code}).getBoundingClientRect();
      return [box.left + box.width / 2, box.top + box.height / 2];
    })()`);
  const isReady = isBundle
    ? "document.querySelectorAll('.door').length > 0"
    : "doors.length > 0 && viewport.width > 0";
  const load = async () => {
    await send("Page.navigate", { url: pathToFileURL(join(here, file)).href });
    for (let attempt = 0; attempt < 80; attempt++) {
      await sleep(250);
      if (await js(isReady).catch(() => false)) break;
    }
    if (!isBundle) await js(PAGE_HELPERS);
    await sleep(2300);
  };
  const enter = async (id) => {
    await js(`showRoom(room("${id}"))`);
    await sleep(1300);
  };
  const leave = async () => {
    await js("showHome()");
    await sleep(1300);
  };
  const undo = async () => {
    await click(await middleOf('byId("undo")'));
    await sleep(1100);
  };
  const close = async () => {
    const hasEnded = new Promise((ended) => chrome.once("exit", ended));
    await Promise.race([send("Browser.close"), sleep(2000)]);
    await Promise.race([hasEnded, sleep(3000)]);
    chrome.kill();
    await rm(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }).catch((error) =>
      console.log(`Profil bleibt liegen: ${error.message}`),
    );
  };

  await send("Runtime.enable");
  await send("Page.enable");
  await resize(width, height);
  if (finger) await send("Emulation.setTouchEmulationEnabled", { enabled: true });
  await load();

  return {
    js,
    hover,
    click,
    drag,
    dragTo,
    press,
    type,
    shot,
    resize,
    middleOf,
    load,
    enter,
    leave,
    undo,
    close,
    errors,
    device: (id) => middleOf(`markOf(deviceById("${id}"))`),
    door: (id) => middleOf(`doorMarks.get(doorById("${id}")).firstElementChild`),
    phase: (index, part = "point") => middleOf(`phaseElements.get(schedule.draft[${index}].id).${part}`),
    label: (roomName) =>
      middleOf(
        `[...document.querySelectorAll(".room-label")].find((label) => label.firstChild.textContent === "${roomName}")`,
      ),
    floor: (x, z) => js(`projectToStage(${x}, 0, ${z})`),
    lights: () => js("Object.fromEntries(rooms.map((room) => [room.id, copy(room.draft)]))"),
    phases: () => js("copy(schedule.draft)"),
  };
}
