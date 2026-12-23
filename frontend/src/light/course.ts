import { DAY_MINUTES, minutesIntoStrip, wrapMinutes } from "../core/clock";
import { clamp, sum } from "../core/numbers";
import type { Lamp, Light, Phase, Room, RoomLight } from "../home/types";

const HARDLY_DIFFERENT = 2;

const WARMTH_WORDS: [below: number, word: string][] = [
  [12, "kühl"],
  [35, "neutral"],
  [55, "warmweiß"],
  [76, "warm"],
];

export const warmthWord = (warmth: number) =>
  WARMTH_WORDS.find(([below]) => warmth < below)?.[1] ?? "sehr warm";

export const lightText = ({ brightness, warmth }: Light) =>
  `${warmthWord(warmth)}, ${Math.round(brightness)} %`;

export const lampLight = (light: RoomLight, lamp: Lamp): Light => light.lamps?.[lamp.id] ?? light;

export const averageLight = (lights: readonly Light[]): Light => ({
  brightness: sum(lights.map((light) => light.brightness)) / lights.length,
  warmth: sum(lights.map((light) => light.warmth)) / lights.length,
});

export const lightIn = (light: RoomLight, room: Room, lamp: Lamp | null = null): Light => {
  if (lamp) return lampLight(light, lamp);
  if (!light.lamps || !room.lamps.length) return light;
  return averageLight(room.lamps.map((each) => lampLight(light, each)));
};

export const shifted = (light: Light, brightnessStep: number, warmthStep: number): Light => ({
  brightness: Math.round(clamp(light.brightness + brightnessStep, 1, 100)),
  warmth: Math.round(clamp(light.warmth + warmthStep, 0, 100)),
});

export const looksLike = (a: Light, b: Light) =>
  Math.abs(a.brightness - b.brightness) <= HARDLY_DIFFERENT &&
  Math.abs(a.warmth - b.warmth) <= HARDLY_DIFFERENT;

export function phaseIndexAt(phases: readonly Phase[], time: number) {
  const current = phases.findLastIndex((phase) => minutesIntoStrip(phase.start) <= minutesIntoStrip(time));
  return current < 0 ? phases.length - 1 : current;
}

export function phaseLength(phases: readonly Phase[], index: number) {
  const next = phases[(index + 1) % phases.length];
  return wrapMinutes(next.start - phases[index].start) || DAY_MINUTES;
}

export const fadeOf = (phases: readonly Phase[], index: number) =>
  Math.min(phases[index].fade, phaseLength(phases, index) - 10);

export function courseLight(
  phases: readonly Phase[],
  lightOfPhase: (phaseId: string) => Light,
  time: number,
): Light {
  const index = phaseIndexAt(phases, time);
  const fade = fadeOf(phases, index);
  const progress = fade > 0 ? clamp(wrapMinutes(time - phases[index].start) / fade, 0, 1) : 1;
  const eased = progress * progress * (3 - 2 * progress);
  const before = lightOfPhase(phases.at(index - 1)!.id);
  const after = lightOfPhase(phases[index].id);
  return {
    brightness: before.brightness + (after.brightness - before.brightness) * eased,
    warmth: before.warmth + (after.warmth - before.warmth) * eased,
  };
}
