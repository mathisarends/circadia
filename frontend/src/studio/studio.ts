import { clockNow } from "../core/clock";
import { Observable } from "../core/observable";
import type { ActiveDrag, ScreenPoint } from "../gestures/drag";
import { Home, type Undo } from "../home/home";
import { loadHome, saveHome } from "../home/storage";
import { isLamp, type Device, type Phase } from "../home/types";
import { phaseIndexAt } from "../light/course";
import { Arranging } from "./arranging";
import { LightEditor } from "./light-editor";
import { Lights } from "./lights";
import { LiveRoom } from "./live-room";
import { Navigation } from "./navigation";
import { PhaseEditor } from "./phase-editor";
import { Player } from "./player";
import { Simulation } from "./simulation";
import type { View } from "./view";

const CLOCK_MOVES_EVERY_MS = 1000;

export class Studio extends Observable {
  readonly home = new Home(loadHome());
  readonly view: View = {
    level: "home",
    room: this.home.hall,
    lamp: null,
    hoveredLamp: null,
    hoveredSensor: null,
    hoveredDoor: null,
    focusedDoor: null,
    hoveredRoom: null,
    phaseId: null,
    hoveredPhaseId: null,
    renamingRoom: null,
    renamingPhaseId: null,
    highlight: null,
  };
  readonly hints = { lightWasChanged: false, lampWasTapped: false };
  readonly player = new Player(this);
  readonly live = new LiveRoom(this);
  readonly lights = new Lights(this);
  readonly lightEditor = new LightEditor(this);
  readonly phaseEditor = new PhaseEditor(this);
  readonly navigation = new Navigation(this);
  readonly arranging = new Arranging(this);
  readonly simulation = new Simulation(this);
  drag: ActiveDrag | null = null;
  blinking: { device: Device; since: number } | null = null;
  measureDropZone: () => DOMRect = () => new DOMRect();
  private readonly undoSteps: Undo[] = [];
  private clockMovedAt = 0;

  get isAtHome() {
    return this.view.level === "home";
  }

  get shownTime() {
    return this.player.previewTime ?? clockNow();
  }

  get shownPhaseIndex() {
    return phaseIndexAt(this.home.phases, this.shownTime);
  }

  get shownPhase() {
    return this.home.phases[this.shownPhaseIndex];
  }

  get focusedLamp() {
    const { lamp, room } = this.view;
    return !this.isAtHome && lamp && room.lamps.includes(lamp) ? lamp : null;
  }

  get canUndo() {
    return this.undoSteps.length > 0;
  }

  isPhaseRingOpen(phase: Phase) {
    const { drag, view } = this;
    if (drag) return drag.kind === "light" && drag.isOnStrip && drag.phaseId === phase.id;
    return !this.player.isPlaying && [view.phaseId, view.hoveredPhaseId].includes(phase.id);
  }

  isInDropZone({ x, y }: ScreenPoint) {
    const { left, right, top, bottom } = this.measureDropZone();
    return x > left && x < right && y > top && y < bottom;
  }

  begin<T extends ActiveDrag>(drag: T): T {
    this.player.stop();
    this.drag = drag;
    this.view.hoveredLamp = null;
    this.changed();
    return drag;
  }

  addUndoStep(undo: Undo) {
    this.undoSteps.push(undo);
  }

  undo() {
    const { home, view, navigation } = this;
    this.undoSteps.pop()?.();
    if (!home.rooms.includes(view.room)) {
      view.room = home.rooms[0];
      if (!this.isAtHome) navigation.showHome();
    }
    if (view.lamp && !home.roomOf(view.lamp)) view.lamp = null;
    this.save();
  }

  applyDraft() {
    this.home.applyDraft();
    this.save();
  }

  save() {
    saveHome(this.home.toSaved());
    this.changed();
  }

  blink(device: Device) {
    if (isLamp(device)) this.blinking = { device, since: performance.now() };
    else this.simulation.pulse(device);
    this.changed();
  }

  advance(now: number) {
    this.player.advance(now);
    this.live.advance(now);
    this.simulation.advance(now);
    if (now - this.clockMovedAt > CLOCK_MOVES_EVERY_MS) {
      this.clockMovedAt = now;
      this.changed();
    }
    this.notifyOnceChanged();
  }
}
