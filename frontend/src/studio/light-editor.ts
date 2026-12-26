import type { Lamp, Light, Room, RoomLight } from "../home/types";
import { looksLike, shifted } from "../light/course";
import type { Studio } from "./studio";

export type LightByRoom = Map<Room, RoomLight>;

export interface LightStep {
  brightness: number;
  warmth: number;
}

const KEY_STEPS: Record<string, LightStep> = {
  ArrowUp: { brightness: 5, warmth: 0 },
  ArrowDown: { brightness: -5, warmth: 0 },
  ArrowLeft: { brightness: 0, warmth: -5 },
  ArrowRight: { brightness: 0, warmth: 5 },
};

export const lightStepFor = (key: string): LightStep | undefined => KEY_STEPS[key];

export class LightEditor {
  constructor(private readonly studio: Studio) {}

  ofPhase(phaseId: string): LightByRoom {
    return new Map(this.studio.home.rooms.map((room) => [room, structuredClone(room.draft[phaseId])]));
  }

  shift(lamp: Lamp | null, phaseId: string, before: LightByRoom, step: LightStep) {
    const { home, view, isAtHome } = this.studio;
    this.studio.hints.lightWasChanged = true;
    if (lamp) return this.shiftLamp(lamp, phaseId, before, step);
    for (const room of isAtHome ? home.rooms : [view.room]) this.shiftRoom(room, phaseId, before, step);
  }

  stepBy(lamp: Lamp | null, phaseIndex: number, step: LightStep) {
    const { home, lights, player } = this.studio;
    const { id } = home.phases[phaseIndex];
    const time = lights.timeOfFullLight(phaseIndex);
    this.studio.addUndoStep(home.remember());
    this.shift(lamp, id, this.ofPhase(id), step);
    player.showTime(time);
  }

  setPhaseLight(room: Room, phaseId: string, light: RoomLight, remember = true) {
    const { home, player, lights } = this.studio;
    if (remember) this.studio.addUndoStep(home.remember());
    room.draft[phaseId] = light;
    this.studio.hints.lightWasChanged = true;
    player.showTime(lights.timeOfFullLight(home.phaseIndexOf(phaseId)));
  }

  private shiftLamp(lamp: Lamp, phaseId: string, before: LightByRoom, step: LightStep) {
    const room = this.studio.home.roomOf(lamp)!;
    const { lamps = {}, ...base } = before.get(room)!;
    if (base.dynamic) return;
    const { [lamp.id]: ownLight = base, ...others } = lamps;
    const light = shifted(ownLight, step.brightness, step.warmth);
    if (ownLight.color && !step.warmth) light.color = ownLight.color;
    const ownLights: Record<string, Light> =
      !light.color && looksLike(light, base) ? others : { ...others, [lamp.id]: light };
    room.draft[phaseId] = Object.keys(ownLights).length ? { ...base, lamps: ownLights } : base;
  }

  private shiftRoom(room: Room, phaseId: string, before: LightByRoom, step: LightStep) {
    const { lamps, ...base } = before.get(room)!;
    if (base.hueBase) {
      if (!step.brightness) return;
      const brightness = shifted(base, step.brightness, 0).brightness;
      room.draft[phaseId] = { ...before.get(room)!, brightness, absolute: base.absolute || base.dynamic };
      return;
    }
    const shift = (light: Light) => shifted(light, step.brightness, step.warmth);
    const light: RoomLight = shift(base);
    if (lamps)
      light.lamps = Object.fromEntries(Object.entries(lamps).map(([id, ownLight]) => [id, shift(ownLight)]));
    room.draft[phaseId] = light;
  }
}
