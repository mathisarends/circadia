import { test as base, expect, type JSHandle, type Locator, type Page } from "@playwright/test";
import type { App } from "../../src/components/app";
import type { Device, Point } from "../../src/home/types";

type ScreenPoint = [x: number, y: number];

const DRAG_STEPS = 16;
const FRAME_MS = 16;

export class HomePage {
  app!: JSHandle<App>;
  readonly tray: Locator;

  constructor(
    readonly page: Page,
    private readonly usesFinger: boolean,
    private readonly address = "/?demo",
  ) {
    this.tray = page.locator("circadia-tray");
  }

  async load() {
    await this.page.goto(this.address);
    await this.page.waitForSelector("circadia-app");
    this.app = await this.page.evaluateHandle(() => document.querySelector("circadia-app")!);
    await this.settle();
  }

  async settle() {
    await this.app.evaluate(async (app) => {
      const nextFrame = () => new Promise((done) => requestAnimationFrame(done));
      const whereIsOrigin = () => JSON.stringify(app.rig.projection.project(0, 0, 0));
      for (let still = 0, before = ""; still < 6; await nextFrame()) {
        const now = whereIsOrigin();
        still = now === before && app.rig.hasLanded ? still + 1 : 0;
        before = now;
      }
    });
  }

  state() {
    return this.app.evaluate(({ studio }) => {
      const { home, view, player, live, simulation } = studio;
      return structuredClone({
        rooms: home.rooms,
        doors: home.doors,
        spare: home.spare,
        waitingRooms: home.waitingRooms,
        phases: home.phases,
        occupiedRoomId: home.occupiedRoom.id,
        hallId: home.hall.id,
        hasUnappliedChanges: home.hasUnappliedChanges,
        isAtHome: studio.isAtHome,
        shownRoomId: view.room.id,
        chosenLampId: view.lamp?.id ?? null,
        openPhaseId: view.phaseId,
        renamingRoomId: view.renamingRoom?.id ?? null,
        shownTime: studio.shownTime,
        shownPhaseId: studio.shownPhase.id,
        previewTime: player.previewTime,
        isPlaying: player.isPlaying,
        liveRoomId: live.room?.id ?? null,
        doorSensorState: simulation.doorSensorState,
      });
    });
  }

  lampLight(id: string) {
    return this.app.evaluate(({ studio }, lampId) => {
      const room = studio.home.rooms.find(({ lamps }) => lamps.some((lamp) => lamp.id === lampId))!;
      return studio.lights.pictured(
        room,
        room.lamps.find((lamp) => lamp.id === lampId)!,
      );
    }, id);
  }

  async room(id: string) {
    return (await this.state()).rooms.find((room) => room.id === id)!;
  }

  async door(id: string) {
    return (await this.state()).doors.find((door) => door.id === id)!;
  }

  async device<T extends Device>(id: string) {
    const { rooms, spare } = await this.state();
    const devices = [...rooms.flatMap(({ lamps, sensors }) => [...lamps, ...sensors]), ...spare];
    return devices.find((device) => device.id === id) as T;
  }

  async roomIdOf(deviceId: string) {
    const { rooms } = await this.state();
    return rooms.find(({ lamps, sensors }) => [...lamps, ...sensors].some(({ id }) => id === deviceId))?.id;
  }

  async roomNames() {
    return (await this.state()).rooms.map(({ name }) => name);
  }

  async enter(id: string) {
    await this.app.evaluate(
      ({ studio }, roomId) =>
        studio.navigation.showRoom(studio.home.rooms.find((room) => room.id === roomId)!),
      id,
    );
    await this.settle();
  }

  async leave() {
    await this.app.evaluate(({ studio }) => studio.navigation.showHome());
    await this.settle();
  }

  async showTime(time: number) {
    await this.app.evaluate(({ studio }, shown) => studio.player.showTime(shown), time);
  }

  async closeRing() {
    await this.app.evaluate(({ studio }) => studio.navigation.chooseLamp(null));
    await this.app.evaluate(({ studio }) => {
      studio.view.phaseId = null;
    });
    await this.page.waitForTimeout(100);
  }

  async undo() {
    await this.press(this.button("Letzte Änderung zurücknehmen"));
    await this.settle();
  }

  button(name: string) {
    return this.page.getByRole("button", { name, exact: true });
  }

  label(roomName: string) {
    return this.page.locator("circadia-room-label .label", { hasText: roomName });
  }

  mark(id: string, part = ".mark") {
    return this.page.locator(`circadia-marks [id="${id}"] ${part}`);
  }

  phase(index: number, part: "point" | "edge" | "fade-end") {
    return this.page.locator("circadia-phase-handles").nth(index).locator(`.${part}`);
  }

  phaseRing(index: number) {
    return this.page.locator("circadia-phase-handles").nth(index).locator("circadia-light-ring");
  }

  phaseTime(index: number) {
    return this.page.locator("circadia-time-row .time").nth(index);
  }

  phaseName(index: number) {
    return this.page.locator("circadia-phase-names .name").nth(index);
  }

  async spaceAt(x: number, y: number, z: number): Promise<ScreenPoint> {
    return this.app.evaluate(
      ({ rig }, [atX, atY, atZ]) => {
        const point = rig.projection.project(atX, atY, atZ);
        return [point.x, point.y] as [number, number];
      },
      [x, y, z],
    );
  }

  floor(...[x, z]: Point) {
    return this.spaceAt(x, 0, z);
  }

  async middleOf(target: Locator | ScreenPoint): Promise<ScreenPoint> {
    if (Array.isArray(target)) return target;
    const box = (await target.boundingBox())!;
    return [box.x + box.width / 2, box.y + box.height / 2];
  }

  async hover(target: Locator | ScreenPoint, pause = 250) {
    await this.page.mouse.move(...(await this.middleOf(target)));
    await this.page.waitForTimeout(pause);
  }

  async press(target: Locator | ScreenPoint) {
    const point = await this.middleOf(target);
    if (this.usesFinger) await this.page.touchscreen.tap(...point);
    else await this.page.mouse.click(...point, { delay: 40 });
    await this.page.waitForTimeout(150);
  }

  async drag(
    target: Locator | ScreenPoint,
    [dx, dy]: ScreenPoint,
    whileHeld: () => Promise<unknown> = async () => {},
  ) {
    const [x, y] = await this.middleOf(target);
    const pointer = this.usesFinger ? await this.finger() : this.mouse();
    await pointer.down(x, y);
    for (let step = 1; step <= DRAG_STEPS; step++) {
      await pointer.move(x + (dx * step) / DRAG_STEPS, y + (dy * step) / DRAG_STEPS);
      await this.page.waitForTimeout(FRAME_MS);
    }
    await this.page.waitForTimeout(120);
    await whileHeld();
    await pointer.up();
    await this.settle();
  }

  async dragTo(from: Locator | ScreenPoint, to: Locator | ScreenPoint, whileHeld?: () => Promise<unknown>) {
    const start = await this.middleOf(from);
    const goal = await this.middleOf(to);
    await this.drag(start, [goal[0] - start[0], goal[1] - start[1]], whileHeld);
  }

  async key(key: string) {
    await this.page.keyboard.press(key);
    await this.page.waitForTimeout(100);
  }

  async type(text: string) {
    await this.page.locator("input:focus").waitFor();
    await this.page.keyboard.insertText(text);
    await this.key("Enter");
  }

  private mouse() {
    const { mouse } = this.page;
    return {
      down: async (x: number, y: number) => {
        await mouse.move(x, y);
        await this.page.waitForTimeout(60);
        await mouse.down();
      },
      move: (x: number, y: number) => mouse.move(x, y),
      up: () => mouse.up(),
    };
  }

  private async finger() {
    const session = await this.page.context().newCDPSession(this.page);
    const touch = (type: "touchStart" | "touchMove" | "touchEnd", touchPoints: { x: number; y: number }[]) =>
      session.send("Input.dispatchTouchEvent", { type, touchPoints });
    return {
      down: (x: number, y: number) => touch("touchStart", [{ x, y }]),
      move: (x: number, y: number) => touch("touchMove", [{ x, y }]),
      up: () => touch("touchEnd", []),
    };
  }
}

export const DESKTOP = { viewport: { width: 1440, height: 900 } };
export const PHONE = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };

export const test = base.extend<{ address: string; home: HomePage }>({
  address: ["/?demo", { option: true }],
  home: async ({ page, hasTouch, address }, use) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.stack ?? error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    const home = new HomePage(page, hasTouch, address);
    await home.load();
    await use(home);
    expect(errors, "errors in the console").toEqual([]);
  },
});

export { expect };
