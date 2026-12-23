import { setClock, setSun } from "../core/clock";
import { Delay } from "../core/delay";
import type { SavedHome } from "../home/home";
import type { Lamp, Light, Room, Sensor } from "../home/types";
import type { HomeLink } from "../studio/home-link";
import type { SwitchedLight } from "../studio/lights";
import type { Studio } from "../studio/studio";
import {
  createClient,
  problemFrom,
  RpcClientError,
  type Client,
  type HomeSchema,
  type LampStateSchema,
  type SensorStateSchema,
  type SnapshotEvent,
} from "./generated/src";
import { LivePreview } from "./live-preview";
import { changeBetween, planOf, savedHomeFrom, type Plan } from "./wire";

const RETRY_AFTER_MS = 1000;
const OFFLINE_IS_SHOWN_AFTER_MS = 1500;
const LONGEST_RECONNECT_DELAY_MS = 2000;

type Watched =
  Awaited<ReturnType<Client["home"]["watch"]>> extends AsyncIterable<infer Event> ? Event : never;

const pause = (milliseconds: number) => new Promise((resume) => setTimeout(resume, milliseconds));

function refusalIn(error: unknown) {
  const problem = problemFrom(error);
  if (problem) return typeof problem.reason === "string" ? problem.reason : problem.title;
  const wasAnswered = error instanceof RpcClientError && error.name === "RpcRemoteError";
  return wasAnswered ? error.message : null;
}

export class LiveLink implements HomeLink {
  readonly isDemo = false;
  savedHome!: SavedHome;
  private readonly api: Client;
  private readonly offline = new Delay();
  private readonly lamps = new Map<string, LampStateSchema>();
  private readonly sensors = new Map<string, SensorStateSchema>();
  private studio: Studio | null = null;
  private latest!: HomeSchema;
  private agreed!: Plan;
  private hasNews = false;
  private isDirty = false;
  private isSaving = false;
  private preview: LivePreview | null = null;

  constructor() {
    this.api = createClient({
      baseUrl: "/",
      rpc: {
        reconnect: true,
        reconnectMaxDelayMs: LONGEST_RECONNECT_DELAY_MS,
        onStateChange: (_, state) => this.showConnection(state === "connected"),
      },
    });
  }

  async open() {
    await new Promise<void>((opened) => void this.watch(opened));
    return this;
  }

  start(studio: Studio) {
    this.studio = studio;
    this.agreed = planOf(studio.home);
    this.showStates(studio);
  }

  save() {
    this.isDirty = true;
    void this.sendChanges();
  }

  advance(now: number) {
    if (this.hasNews) this.adoptNews();
    this.advancePreview(now);
  }

  reportedLight({ id }: Lamp): SwitchedLight | null {
    const state = this.lamps.get(id);
    return state ? { ...state.light, isOn: state.isOn } : null;
  }

  reportMotion({ id }: Sensor) {
    this.runQuietly(this.api.simulation.reportMotion({ sensor_id: id }));
  }

  leaveRoom({ id }: Room) {
    this.runQuietly(this.api.simulation.leaveRoom({ room_id: id }));
  }

  startOver() {}

  private async watch(opened: () => void) {
    for (;;) {
      try {
        for await (const event of await this.api.home.watch()) {
          this.receive(event);
          opened();
        }
      } catch (error) {
        console.info("Die Verbindung wird neu aufgebaut.", error);
      }
      this.showConnection(false);
      await pause(RETRY_AFTER_MS);
    }
  }

  private receive(event: Watched) {
    switch (event.type) {
      case "snapshot":
        return this.receiveSnapshot(event);
      case "home":
        return this.receiveHome(event.home);
      case "lamp":
        this.lamps.set(event.lamp.id, event.lamp);
        break;
      case "sensor":
        this.receiveSensor(event.sensor);
        break;
    }
    if (this.studio) this.showStates(this.studio);
  }

  private receiveSnapshot({ minute, home, lamps, sensors }: SnapshotEvent) {
    this.showConnection(true);
    setClock(minute);
    this.lamps.clear();
    this.sensors.clear();
    for (const lamp of lamps) this.lamps.set(lamp.id, lamp);
    for (const sensor of sensors) this.sensors.set(sensor.id, sensor);
    this.receiveHome(home);
  }

  private receiveHome(home: HomeSchema) {
    setSun(home.sun);
    this.latest = home;
    this.hasNews = true;
    if (!this.studio) this.savedHome = savedHomeFrom(home);
  }

  private receiveSensor(state: SensorStateSchema) {
    const wasActive = this.sensors.get(state.id)?.isActive ?? false;
    this.sensors.set(state.id, state);
    const { studio } = this;
    const sensor = studio?.home.rooms.flatMap(({ sensors }) => sensors).find(({ id }) => id === state.id);
    if (studio && sensor && state.isActive && !wasActive) studio.simulation.pulse(sensor);
  }

  private async sendChanges() {
    const { studio } = this;
    if (this.isSaving || !studio) return;
    this.isSaving = true;
    while (this.isDirty) {
      const plan = planOf(studio.home);
      const change = changeBetween(this.agreed, plan);
      this.isDirty = false;
      if (!change) break;
      try {
        this.receiveHome(await this.api.home.change(change));
        this.agreed = plan;
      } catch (error) {
        const refusal = refusalIn(error);
        if (refusal) studio.notices.warn("Nicht gespeichert", refusal);
        else {
          this.isDirty = true;
          await pause(RETRY_AFTER_MS);
        }
      }
    }
    this.isSaving = false;
    this.hasNews = true;
  }

  private adoptNews() {
    const { studio } = this;
    if (!studio || studio.drag || this.isDirty || this.isSaving) return;
    this.hasNews = false;
    const before = planOf(studio.home);
    studio.home.adopt(savedHomeFrom(this.latest));
    this.agreed = planOf(studio.home);
    if (changeBetween(before, this.agreed)) studio.forgetUndoSteps();
    studio.keepViewInHome();
    this.showStates(studio);
  }

  private showStates(studio: Studio) {
    const { home, simulation } = studio;
    const isSeenIn = (room: Room) => room.sensors.some(({ id }) => this.sensors.get(id)?.isActive);
    for (const room of home.rooms) {
      room.isLit = room.lamps.some(({ id }) => this.lamps.get(id)?.isOn);
      for (const sensor of room.sensors) sensor.battery = this.sensors.get(sensor.id)?.battery ?? null;
    }
    const seenRoom = isSeenIn(home.occupiedRoom) ? home.occupiedRoom : home.rooms.find(isSeenIn);
    if (seenRoom && !simulation.visitor.isVisible) home.occupiedRoom = simulation.resident.room = seenRoom;
    simulation.resident.isVisible = isSeenIn(home.occupiedRoom);
    studio.changed();
  }

  private advancePreview(now: number) {
    const { studio } = this;
    const room = studio?.live.room ?? null;
    if (this.preview?.roomId !== room?.id) {
      this.preview?.end();
      this.preview = room && new LivePreview(this.api, room.id, () => studio?.live.show(null));
    }
    if (!studio || !room || !this.preview) return;
    const lights: Record<string, Light> = {};
    for (const lamp of room.lamps) {
      const { brightness, warmth } = studio.lights.draft(room, lamp);
      lights[lamp.id] = { brightness: Math.round(brightness), warmth: Math.round(warmth) };
    }
    void this.preview.show(lights, now);
  }

  private showConnection(isConnected: boolean) {
    this.offline.cancel();
    if (isConnected) this.studio?.notices.showOffline(false);
    else this.offline.start(OFFLINE_IS_SHOWN_AFTER_MS, () => this.studio?.notices.showOffline(true));
  }

  private runQuietly(request: Promise<void>) {
    request.catch((error: unknown) => console.info("Das Haus hat nicht geantwortet.", error));
  }
}
