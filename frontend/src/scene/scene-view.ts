import { ACESFilmicToneMapping, Scene, WebGLRenderer } from "three";
import { daylightAt } from "../core/clock";
import { prefersLessMotion } from "../core/dom";
import { clamp } from "../core/numbers";
import { roomsBeside } from "../home/doors";
import { WALL_HEIGHT } from "../home/measures";
import { isLamp, type Door, type Lamp, type Room, type Sensor } from "../home/types";
import { averageLight } from "../light/course";
import type { Studio } from "../studio/studio";
import type { CameraRig } from "./camera-rig";
import { DoorSill } from "./door-sill";
import { FloorLines } from "./floor-lines";
import { LampModel, lampStrength } from "./lamp-model";
import { createLook, lampThreeColor, WHITE } from "./look";
import { PersonModel } from "./person-model";
import { PlumbLine } from "./plumb-line";
import { PulseRings } from "./pulse-rings";
import { RoomModel } from "./room-model";
import { SensorModel } from "./sensor-model";

const CUT_WALL_HEIGHT = 0.16;
const MOST_SHADOW_LAMPS = 4;
const FIRST_ROOM_RISES_AFTER_MS = 350;
const NEXT_ROOM_RISES_AFTER_MS = 260;
const RETURN_TO_NOW_LASTS_MS = 600;

export class SceneView {
  readonly sensorModels = new Map<Sensor, SensorModel>();
  private readonly renderer: WebGLRenderer;
  private readonly overlay = new Scene();
  private readonly look = createLook();
  private readonly roomModels = new Map<Room, RoomModel>();
  private readonly lampModels = new Map<Lamp, LampModel>();
  private readonly doorSills = new Map<Door, DoorSill>();
  private readonly people: PersonModel[];
  private readonly pulseRings = new PulseRings(this.overlay, this.look.pulse);
  private readonly floorLines = new FloorLines(this.overlay);
  private readonly plumbLine = new PlumbLine(this.overlay);
  private needsSync = true;
  private needsDrawing = true;
  private shadowsAreReady = false;
  private advancedAt = performance.now();

  constructor(
    canvas: HTMLCanvasElement,
    private readonly studio: Studio,
    private readonly rig: CameraRig,
  ) {
    this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
    this.renderer.autoClear = false;
    this.renderer.shadowMap.enabled = true;
    this.renderer.toneMapping = ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.setClearColor(0, 0);
    const start = performance.now() + FIRST_ROOM_RISES_AFTER_MS;
    studio.home.rooms.forEach((room, index) => this.addRoom(room, start + index * NEXT_ROOM_RISES_AFTER_MS));
    this.people = [
      new PersonModel(studio.simulation.resident, "#d9822b"),
      new PersonModel(studio.simulation.visitor, "#4f79a8"),
    ];
    studio.subscribe(() => {
      this.needsSync = this.needsDrawing = true;
    });
    rig.subscribe(() => this.wake());
  }

  resize() {
    const { width, height } = this.rig.projection;
    this.renderer.setPixelRatio(Math.min(width > 1400 ? 1.5 : 2, devicePixelRatio || 1));
    this.renderer.setSize(width, height, false);
    this.wake();
  }

  advance(now: number) {
    const { home, simulation, shownTime } = this.studio;
    const seconds = Math.min(0.05, (now - this.advancedAt) / 1000);
    this.advancedAt = now;
    if (!this.rig.projection.width) return;
    if (this.needsSync) this.sync();
    const daylight = daylightAt(shownTime);
    for (const room of home.rooms) {
      const model = this.roomModels.get(room)!;
      const isRisen = now > model.risesAt;
      this.fadeLamps(model, isRisen, seconds);
      this.moveRoom(model, isRisen);
      this.moveWalls(model);
      this.showPlacingGrid(model);
      this.paintRoom(model, daylight, now);
    }
    this.paintDoors(daylight);
    this.showPeople();
    this.castFirstShadows(now);
    if (this.pulseRings.advance(simulation.pulses, now)) this.wake();
    if (this.needsDrawing) this.draw();
  }

  private wake() {
    this.needsDrawing = true;
  }

  private draw() {
    const { camera } = this.rig.projection;
    this.needsDrawing = false;
    this.renderer.clear();
    for (const { scene } of this.roomModels.values()) this.renderer.render(scene, camera);
    this.renderer.render(this.overlay, camera);
  }

  private sync() {
    const { home, view, drag, isAtHome } = this.studio;
    this.needsSync = false;
    for (const [room, model] of this.roomModels) if (!home.rooms.includes(room)) this.removeRoom(room, model);
    for (const room of home.rooms) if (!this.roomModels.has(room)) this.addRoom(room, performance.now());
    this.syncLamps();
    this.syncDoors();
    for (const model of this.roomModels.values()) if (model.shape(home)) this.refreshShadows(model.room);
    this.syncSensors();
    const carried = drag?.kind === "device" && isLamp(drag.device) ? drag.device : null;
    this.plumbLine.showBelow(carried?.kind === "ceiling" ? carried : null);
    const knobSize = isAtHome ? clamp(this.rig.distance * 0.0042, 0.04, 0.12) : 0.05;
    this.floorLines.show(view.highlight, home.rooms, knobSize);
  }

  private addRoom(room: Room, risesAt: number) {
    this.roomModels.set(room, new RoomModel(room, risesAt, this.look));
  }

  private removeRoom(room: Room, model: RoomModel) {
    for (const models of [this.lampModels, this.sensorModels] as Map<unknown, LampModel | SensorModel>[])
      for (const [device, deviceModel] of models)
        if (deviceModel.room === room) {
          deviceModel.dispose();
          models.delete(device);
        }
    model.dispose();
    this.roomModels.delete(room);
  }

  private lampModelsIn(room: Room) {
    return room.lamps.map((lamp) => this.lampModels.get(lamp)).filter((model) => model !== undefined);
  }

  private refreshShadows(room: Room) {
    for (const { light } of this.lampModelsIn(room)) if (light.castShadow) light.shadow.needsUpdate = true;
  }

  private syncLamps() {
    const { home } = this.studio;
    for (const [lamp, model] of this.lampModels)
      if (!home.roomOf(lamp)) {
        model.dispose();
        this.lampModels.delete(lamp);
        this.refreshShadows(model.room);
      }
    for (const room of home.rooms)
      for (const lamp of room.lamps) {
        const known = this.lampModels.get(lamp);
        const model = known?.isStillRight(room) ? known : this.replaceLampModel(room, lamp, known);
        if (model.seat()) this.refreshShadows(room);
      }
  }

  private replaceLampModel(room: Room, lamp: Lamp, before: LampModel | undefined) {
    before?.dispose();
    this.lampModels.delete(lamp);
    if (before) this.refreshShadows(before.room);
    const model = new LampModel(lamp, room, this.roomModels.get(room)!, this.overlay, this.look);
    if (before) model.shown = before.shown;
    const shadowLamps = this.lampModelsIn(room).filter(({ light }) => light.castShadow);
    if (lamp.kind === "ceiling" && shadowLamps.length < MOST_SHADOW_LAMPS) model.enableShadows();
    this.lampModels.set(lamp, model);
    return model;
  }

  private syncSensors() {
    const { home, view, drag, isAtHome } = this.studio;
    for (const [sensor, model] of this.sensorModels)
      if (home.roomOf(sensor) !== model.room) {
        model.dispose();
        this.sensorModels.delete(sensor);
      }
    for (const room of home.rooms)
      for (const sensor of room.sensors) {
        const model =
          this.sensorModels.get(sensor) ??
          new SensorModel(sensor, room, this.roomModels.get(room)!, this.overlay);
        this.sensorModels.set(sensor, model);
        model.seat();
        const isHeld = drag?.kind === "device" && drag.device === sensor;
        const isReachable = isAtHome || room === view.room;
        model.showField(isReachable && (isHeld || view.hoveredSensor === sensor));
      }
  }

  private syncDoors() {
    const { doors } = this.studio.home;
    for (const [door, sill] of this.doorSills)
      if (!doors.includes(door)) {
        sill.dispose();
        this.doorSills.delete(door);
      }
    for (const door of doors) {
      const sill = this.doorSills.get(door) ?? new DoorSill(door, this.overlay);
      this.doorSills.set(door, sill);
      sill.seat();
    }
  }

  private approach(current: number, goal: number, share: number, closeEnough: number) {
    if (Math.abs(goal - current) <= closeEnough) return current;
    this.wake();
    return current + (goal - current) * (prefersLessMotion ? 1 : share);
  }

  private fadeLamps(model: RoomModel, isRisen: boolean, seconds: number) {
    const { player, lights } = this.studio;
    const { room } = model;
    const lampModels = this.lampModelsIn(room);
    const isBackForAWhile = performance.now() - player.returnedToNowAt > RETURN_TO_NOW_LASTS_MS;
    const fadesOutSlowly = !prefersLessMotion && player.previewTime === null && isBackForAWhile;
    const share = prefersLessMotion ? 1 : this.shadowsAreReady ? 0.3 : 0.06;
    for (const lampModel of lampModels) {
      const light = lights.pictured(room, lampModel.lamp);
      const target = { ...light, isOn: light.isOn && isRisen };
      if (lampModel.fade({ target, share, fadesOutSlowly, seconds })) this.wake();
    }
    model.glow = lampModels.length
      ? averageLight(lampModels.map(({ shown }) => shown))
      : { brightness: 0, warmth: 0 };
  }

  private moveRoom(model: RoomModel, isRisen: boolean) {
    const { view, drag, isAtHome } = this.studio;
    const { room, contents } = model;
    const isBeingRemoved = drag?.kind === "room" && drag.room === room && drag.isOut;
    const isHidden = !isRisen || (!isAtHome && room !== view.room) || isBeingRemoved;
    const goal = isHidden ? 1 : 0;
    if (model.sunken !== goal) {
      if (!isHidden && model.sunken < 0.02) this.refreshShadows(room);
      const isClose = Math.abs(goal - model.sunken) < 0.005;
      const share = this.shadowsAreReady ? 0.13 : 0.075;
      model.sunken = isClose || prefersLessMotion ? goal : model.sunken + (goal - model.sunken) * share;
      this.wake();
    }
    contents.scale.y = 1 - 0.97 * model.sunken;
    contents.visible = model.sunken < 0.98;
  }

  private moveWalls({ room, walls, sunken }: RoomModel) {
    const [viewX, viewZ] = this.rig.viewDirection;
    const isEmptyAtHome = this.studio.isAtHome && !room.lamps.length;
    for (const { mesh, wall } of walls.pieces) {
      const blocksView = -wall.nx * viewX - wall.nz * viewZ > 0.2;
      const height = blocksView || (wall.isShared && isEmptyAtHome) ? CUT_WALL_HEIGHT : WALL_HEIGHT;
      const goal = Math.max(0.03, height * (1 - 0.95 * sunken));
      mesh.scale.y = this.approach(mesh.scale.y, goal, 0.16, 0.004);
    }
  }

  private showPlacingGrid({ room, grid }: RoomModel) {
    const { home, drag } = this.studio;
    const isPlacingHere = drag?.kind === "device" && home.roomOf(drag.device) === room;
    grid.material.opacity = this.approach(grid.material.opacity, isPlacingHere ? 0.34 : 0, 0.16, 0.004);
    grid.visible = grid.material.opacity > 0.01;
  }

  private paintRoom({ room, glow, sunken, daylight: skyLight }: RoomModel, daylight: number, now: number) {
    const { drag, blinking, simulation } = this.studio;
    const isArranging = drag?.kind === "device" || drag?.kind === "room" || drag?.kind === "door";
    const helpLight = isArranging ? 0.7 : room.lamps.length ? 0 : 0.6;
    const softColor = lampThreeColor(glow.warmth).lerp(WHITE, 0.2);
    skyLight.intensity =
      (0.45 + 2 * daylight + helpLight) * (1 - 0.72 * sunken) +
      0.55 * sunken * Math.sqrt(lampStrength(glow.brightness));
    skyLight.color.set(daylight > 0.5 ? "#e6eeff" : "#8fa0dc").lerp(softColor, sunken * 0.8);
    for (const model of this.lampModelsIn(room)) {
      const isLifted = drag?.kind === "device" && drag.device === model.lamp;
      const blinkingFor = blinking?.device === model.lamp ? now - blinking.since : Infinity;
      if (model.paint({ daylight, sunken, isLifted, blinkingFor })) this.wake();
    }
    for (const sensor of room.sensors)
      this.sensorModels.get(sensor)?.paint(Boolean(sensor.atDoor) && simulation.isDoorSensorDown);
  }

  private paintDoors(daylight: number) {
    const { home, view, isAtHome } = this.studio;
    for (const [door, sill] of this.doorSills) {
      const beside = roomsBeside(home.rooms, door);
      const shownRoom = isAtHome ? beside[0] : view.room;
      const isReachable = beside.includes(shownRoom);
      sill.paint(isReachable && this.roomModels.get(shownRoom)!.sunken < 0.5, daylight);
    }
  }

  private castFirstShadows(now: number) {
    if (this.shadowsAreReady) return;
    const { view, isAtHome, home } = this.studio;
    const isUp = [...this.roomModels.values()].every(
      ({ room, sunken, risesAt }) => now > risesAt && (sunken === 0 || (!isAtHome && room !== view.room)),
    );
    if (!isUp) return;
    this.shadowsAreReady = true;
    for (const room of home.rooms) this.refreshShadows(room);
    this.wake();
  }

  private showPeople() {
    for (const { person, figure } of this.people) {
      const roomModel = this.roomModels.get(person.room);
      const isVisible = person.isVisible && roomModel !== undefined && roomModel.sunken < 0.5;
      if (figure.visible !== isVisible) this.wake();
      figure.visible = isVisible;
      roomModel?.scene.add(figure);
    }
    for (const model of this.people) model.pose();
  }
}
