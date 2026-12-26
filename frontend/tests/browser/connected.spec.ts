import type { WebSocketRoute } from "@playwright/test";
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import type { Lamp } from "../../src/home/types";
import { DESKTOP, expect, HomePage, test } from "./home-page";

test.use({ ...DESKTOP, address: "/" });
test.describe.configure({ mode: "serial" });

const CONFIG = join(process.env.CIRCADIA_TEST_HOME!, "circadia.yml");
const READING_LAMP = "00000000-0000-4000-8000-000000000003";
const DRESSER_LAMP = "00000000-0000-4000-8000-000000000009";
const NEW_SENSOR = "0x0000000000000004";

const readConfig = () => readFile(CONFIG, "utf8");

test("the heating preview follows the clock and leaves the saved home alone", async ({ home }) => {
  const saved = await readConfig();
  const presence = home.page.getByRole("switch", { name: /Heizvorschau/ });
  const office = home.label("Arbeitszimmer").locator(".temperature");
  await home.showTime(600);
  await expect(office).toHaveText("21 °C");
  await expect(home.label("Flur").locator(".temperature")).toHaveCount(0);
  await home.showTime(1200);
  await expect(office).toHaveText("22 °C");
  await home.press(presence);
  await expect(presence).toHaveAttribute("aria-checked", "false");
  await expect(office).toHaveText("17 °C");
  await home.showTime(1380);
  await expect(home.label("Schlafzimmer").locator(".temperature")).toHaveText("16 °C");
  await home.press(presence);
  await expect(office).toHaveText("18 °C");
  expect(await readConfig()).toBe(saved);
});

test("the climate label distinguishes live air from the scheduled temperature", async ({ home }) => {
  const saved = await readConfig();
  await home.showTime(600);
  await home.app.evaluate(({ studio }) => {
    studio.home.climate.set("arbeitszimmer", { temperature: 20.5, humidity: 65, advice: "ventilate" });
    studio.changed();
  });
  const office = home.label("Arbeitszimmer").locator(".climate");
  await expect(office).toContainText("20,5 °C · 65 %");
  await expect(office).toContainText("Soll 21 °C · Jetzt lüften");
  await home.showTime(1380);
  await expect(office).toContainText("Soll 18 °C · Jetzt lüften");
  expect(await readConfig()).toBe(saved);
});

test("a lamp that is switched off elsewhere goes out in the picture", async ({ home }) => {
  await expect.poll(() => home.lampLight(READING_LAMP)).toMatchObject({ isOn: true });

  await home.page.request.put(`/api/v1/simulation/lamps/${READING_LAMP}`, { data: { isOn: false } });
  await expect.poll(() => home.lampLight(READING_LAMP)).toMatchObject({ isOn: false });

  await home.page.request.put(`/api/v1/simulation/lamps/${READING_LAMP}`, { data: { isOn: true } });
  await expect.poll(() => home.lampLight(READING_LAMP)).toMatchObject({ isOn: true });
});

test("a visitor lights the corridor through the backend", async ({ home }) => {
  expect((await home.room("flur")).isLit).toBe(false);
  await home.key("b");
  await expect.poll(async () => (await home.room("flur")).isLit, { timeout: 8000 }).toBe(true);
  expect((await home.state()).occupiedRoomId).toBe("arbeitszimmer");

  await home.key("v");
  await expect.poll(async () => (await home.room("flur")).isLit, { timeout: 8000 }).toBe(false);
});

test("changes are saved in the YAML file and reach a second window", async ({ home, context }) => {
  const second = new HomePage(await context.newPage(), false, "/");
  await second.load();
  await home.page.bringToFront();
  await home.app.evaluate(({ studio }) => {
    const bedroom = studio.home.rooms.find(({ id }) => id === "schlafzimmer")!;
    studio.arranging.renameRoom(bedroom, "Gästezimmer");
    bedroom.draft.abend = { brightness: 33, warmth: 66 };
    studio.applyDraft();
  });

  await expect.poll(readConfig).toContain("name: Gästezimmer");
  await expect.poll(readConfig).toContain("abend: {brightness: 33");
  await second.page.bringToFront();
  await expect.poll(() => second.roomNames()).toContain("Gästezimmer");
  await expect
    .poll(async () => (await second.room("schlafzimmer")).draft.abend)
    .toEqual({ brightness: 33, warmth: 66 });
  expect((await home.state()).hasUnappliedChanges).toBe(false);
});

test("an edit in the YAML file appears, and own unsaved light stays", async ({ home }) => {
  await home.app.evaluate(({ studio }) => {
    studio.home.rooms.find(({ id }) => id === "flur")!.draft.tag.brightness = 71;
  });
  await writeFile(CONFIG, (await readConfig()).replace("turn_off_after: 90s", "turn_off_after: 2m"));

  await expect.poll(async () => (await home.room("flur")).holdSeconds, { timeout: 8000 }).toBe(120);
  expect((await home.room("flur")).draft.tag.brightness).toBe(71);
  expect((await home.state()).hasUnappliedChanges).toBe(true);
});

test("Live shows the edited light on the lamps until it is switched off", async ({ home, context }) => {
  const watcher = new HomePage(await context.newPage(), false, "/");
  await watcher.load();
  await home.page.bringToFront();
  await home.enter("schlafzimmer");
  expect(await watcher.lampLight(DRESSER_LAMP)).toMatchObject({ isOn: false });

  await home.press(home.page.getByRole("switch"));
  await home.app.evaluate(({ studio }) => {
    for (const phase of studio.home.phases) studio.view.room.draft[phase.id] = { brightness: 77, warmth: 12 };
    studio.changed();
  });
  await expect
    .poll(() => watcher.lampLight(DRESSER_LAMP), { timeout: 8000 })
    .toEqual({ brightness: 77, warmth: 12, isOn: true });

  await home.press(home.page.getByRole("switch"));
  await expect.poll(() => watcher.lampLight(DRESSER_LAMP)).toMatchObject({ isOn: false });
});

test("a refused change is explained and taken back", async ({ home }) => {
  await home.app.evaluate(({ studio }, sensorId) => {
    studio.arranging.addEmptyRoom();
    const room = studio.home.rooms.at(-1)!;
    studio.navigation.stopRenaming();
    const sensor = studio.home.spare.find(({ id }) => id === sensorId)!;
    studio.home.moveDeviceTo(sensor, room);
    studio.save();
  }, NEW_SENSOR);

  await expect(home.page.locator("circadia-notice")).toContainText("Nicht gespeichert");
  await expect(home.page.locator("circadia-notice")).toContainText("has no Hue room");
  await expect.poll(async () => (await home.state()).spare.map(({ id }) => id)).toContain(NEW_SENSOR);
});

test("the app opens as soon as the backend answers", async ({ page }) => {
  let refusals = 0;
  let isDown = true;
  await page.routeWebSocket(/\/live$/, (socket) => {
    if (!isDown) return void socket.connectToServer();
    refusals++;
    return void socket.close();
  });
  await page.goto("/");
  await expect.poll(() => refusals, { timeout: 8000 }).toBeGreaterThan(2);
  await expect(page.locator("circadia-app")).toHaveCount(0);

  isDown = false;
  await expect(page.locator("circadia-app")).toBeVisible({ timeout: 8000 });
});

test("a connection the backend ended for good is opened again", async ({ page, home }) => {
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket(/\/live$/, (socket) => {
    socket.connectToServer();
    sockets.push(socket);
  });
  await home.load();

  await sockets[0]!.close({ code: 1008, reason: "policy" });
  await page.request.put(`/api/v1/simulation/lamps/${READING_LAMP}`, { data: { isOn: false } });
  await expect.poll(() => home.lampLight(READING_LAMP), { timeout: 8000 }).toMatchObject({ isOn: false });
  await expect(page.locator("circadia-notice")).not.toContainText("Keine Verbindung");

  await page.request.put(`/api/v1/simulation/lamps/${READING_LAMP}`, { data: { isOn: true } });
  await expect.poll(() => home.lampLight(READING_LAMP)).toMatchObject({ isOn: true });
});

test("a dropped connection comes back, and changes made meanwhile are saved", async ({ page, home }) => {
  const sockets: WebSocketRoute[] = [];
  let isDown = false;
  await page.routeWebSocket(/\/live$/, (socket) => {
    if (isDown) return void socket.close();
    socket.connectToServer();
    sockets.push(socket);
  });
  await home.load();

  isDown = true;
  for (const socket of sockets) await socket.close({ code: 1012, reason: "restart" });
  await expect(page.locator("circadia-notice")).toContainText("Keine Verbindung", { timeout: 8000 });
  const { x } = await home.device<Lamp>(READING_LAMP);
  await home.app.evaluate(({ studio }, lampId) => {
    const office = studio.home.rooms.find(({ id }) => id === "arbeitszimmer")!;
    office.lamps.find(({ id }) => id === lampId)!.x += 0.5;
    studio.save();
  }, READING_LAMP);
  isDown = false;

  await expect(page.locator("circadia-notice")).not.toContainText("Keine Verbindung", { timeout: 8000 });
  const saved = async () => {
    const home = await (await page.request.get("/api/v1/home")).json();
    return home.rooms
      .flatMap(({ lamps }: { lamps: Lamp[] }) => lamps)
      .find(({ id }: Lamp) => id === READING_LAMP).x;
  };
  await expect.poll(saved, { timeout: 8000 }).toBeCloseTo(x + 0.5);
});

test("a Hue scene can be dimmed for just one phase and survives reload", async ({ home }) => {
  await home.enter("arbeitszimmer");
  await home.showTime(1200);
  const picker = home.page.getByRole("button", { name: "Hue-Szene auswählen" });
  await picker.click();
  const scene = home.page.getByRole("combobox", { name: "Hue-Szene" });
  await scene.selectOption({ label: "Sonnenuntergang" });
  await home.page.getByRole("slider", { name: /Anteil der Szene/ }).fill("40");
  expect((await home.room("arbeitszimmer")).draft.abend).toMatchObject({ hueBase: "sunset", brightness: 40 });
  const dynamic = home.page.getByRole("checkbox", { name: "Dynamische Farben" });
  await dynamic.check();
  expect((await home.room("arbeitszimmer")).draft.abend).toMatchObject({ dynamic: true, absolute: true });
  await expect(home.page.getByText("Einzelne Lampen")).toBeHidden();
  await dynamic.uncheck();
  await home.page.getByRole("checkbox", { name: "Absolute Helligkeit" }).uncheck();
  await home.page.getByText("Einzelne Lampen").click();
  await home.page.getByRole("checkbox", { name: "Leselampe aus" }).check();
  expect(await readConfig()).not.toContain("brightness_factor:");
  await picker.click();
  await home.page.getByRole("button", { name: "Übernehmen" }).click();
  await expect.poll(readConfig).toContain("brightness_factor: 0.4");
  expect(await readConfig()).toContain("leselampe: off");
  await home.load();
  await expect
    .poll(async () => (await home.room("arbeitszimmer")).applied.abend)
    .toMatchObject({
      hueBase: "sunset",
      brightness: 40,
      lamps: { [READING_LAMP]: { brightness: 0 } },
    });
});
