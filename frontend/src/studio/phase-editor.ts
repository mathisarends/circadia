import { DAY_MINUTES, minutesIntoStrip, sun, timeInStrip, type SunEvent } from "../core/clock";
import { freeId } from "../core/collections";
import { clamp } from "../core/numbers";
import type { Phase } from "../home/types";
import { phaseIndexAt, phaseLength } from "../light/course";
import type { Studio } from "./studio";

const MOST_PHASES = 8;
const LONGEST_FADE = 180;
const SHORTEST_PHASE = 30;
const PUSHED_AWAY_BELOW = 20;
const SUN_SNAP = 12;
const PHASE_NAMES: [from: number, name: string][] = [
  [240, "Früh"],
  [360, "Morgen"],
  [480, "Vormittag"],
  [690, "Mittag"],
  [840, "Nachmittag"],
  [1020, "Vorabend"],
  [1110, "Abend"],
  [1230, "Spätabend"],
  [1380, "Nacht"],
];

const roundToFive = (minutes: number) => Math.round(minutes / 5) * 5;
const SUN_EVENTS: SunEvent[] = ["rise", "set"];

const sunEventAt = (start: number) =>
  sun.isKnown ? SUN_EVENTS.find((event) => sun[event] === start) : undefined;

const snapToSun = (minutes: number) =>
  (sun.isKnown ? SUN_EVENTS : [])
    .map((event) => minutesIntoStrip(sun[event]))
    .find((sunMinutes) => Math.abs(minutes - sunMinutes) <= SUN_SNAP) ?? minutes;

export class PhaseEditor {
  constructor(private readonly studio: Studio) {}

  toggle(phaseId: string) {
    const { view, lights, home, player } = this.studio;
    view.phaseId = view.phaseId === phaseId ? null : phaseId;
    player.showTime(lights.timeOfFullLight(home.phaseIndexOf(phaseId)));
  }

  remove(phaseId: string) {
    const { view, lights, home, player } = this.studio;
    if (home.phases.length < 2) return;
    const time = lights.timeOfFullLight(home.phaseIndexOf(phaseId));
    this.studio.addUndoStep(home.remember());
    home.phases = home.phases.filter((phase) => phase.id !== phaseId);
    home.forgetLightsOfRemovedPhases();
    view.phaseId = view.hoveredPhaseId = null;
    player.showTime(time);
  }

  rename(phaseId: string, name: string) {
    const { home } = this.studio;
    this.studio.addUndoStep(home.remember());
    home.phases[home.phaseIndexOf(phaseId)].name = name;
    this.studio.changed();
  }

  splitTimeNear(time: number) {
    const { phases } = this.studio.home;
    const minutes = Math.round(minutesIntoStrip(time) / 15) * 15;
    const fits =
      phases.length < MOST_PHASES &&
      minutes >= 15 &&
      minutes <= DAY_MINUTES - SHORTEST_PHASE &&
      phases.every((phase) => Math.abs(minutesIntoStrip(phase.start) - minutes) >= SHORTEST_PHASE);
    return fits ? timeInStrip(minutes) : null;
  }

  split() {
    const { home, view, lights, player } = this.studio;
    const start = this.splitTimeNear(this.studio.shownTime);
    if (start === null) return;
    this.studio.addUndoStep(home.remember());
    const divided = home.phases[phaseIndexAt(home.phases, start)];
    const name = this.freeName(start);
    const phase: Phase = { id: freeId(name, home.phases), name, start, fade: 30 };
    home.phases = [...home.phases, phase].sort(
      (a, b) => minutesIntoStrip(a.start) - minutesIntoStrip(b.start),
    );
    for (const room of home.rooms) room.draft[phase.id] = structuredClone(room.draft[divided.id]);
    view.phaseId = phase.id;
    player.showTime(lights.timeOfFullLight(home.phaseIndexOf(phase.id)));
  }

  stepStart(phaseId: string, minutes: number) {
    const { home } = this.studio;
    const index = home.phaseIndexOf(phaseId);
    this.studio.addUndoStep(home.remember());
    this.setStart(index, home.phases, minutesIntoStrip(home.phases[index].start) + minutes, { snaps: false });
  }

  stepFade(phaseId: string, minutes: number) {
    const { home } = this.studio;
    const index = home.phaseIndexOf(phaseId);
    this.studio.addUndoStep(home.remember());
    this.setFade(index, home.phases[index].fade + minutes);
  }

  setStart(
    index: number,
    originalPhases: readonly Phase[],
    wantedMinutes: number,
    { snaps = true } = {},
  ): Phase | null {
    const { home, player } = this.studio;
    const { sun: _, ...phase }: Phase = originalPhases[index];
    const before = originalPhases[index - 1] as Phase | undefined;
    const after = originalPhases[index + 1] as Phase | undefined;
    const rounded = roundToFive(wantedMinutes);
    let minutes = snaps ? snapToSun(rounded) : rounded;
    let pushedAway: Phase | null = null;
    if (before && minutes < minutesIntoStrip(before.start) + PUSHED_AWAY_BELOW) {
      minutes = minutesIntoStrip(before.start);
      pushedAway = before;
    } else if (after && minutes > minutesIntoStrip(after.start) - PUSHED_AWAY_BELOW) {
      minutes = minutesIntoStrip(after.start);
      pushedAway = originalPhases[index];
    }

    const start = timeInStrip(clamp(minutes, 15, DAY_MINUTES - SHORTEST_PHASE));
    const event = sunEventAt(start);
    const moved: Phase = { ...phase, start, ...(event && { sun: event }) };
    home.phases = originalPhases
      .filter(({ id }) => id !== pushedAway?.id)
      .map((other) => (other.id === moved.id ? moved : { ...other }));
    player.showTime(start + (pushedAway?.id === moved.id ? 0 : moved.fade / 2));
    return pushedAway;
  }

  setFade(index: number, minutes: number) {
    const { home, player } = this.studio;
    const phase = home.phases[index];
    const longest = Math.min(LONGEST_FADE, phaseLength(home.phases, index) - 15);
    phase.fade = clamp(roundToFive(minutes), 0, longest);
    player.showTime(phase.start + phase.fade / 2);
  }

  private freeName(time: number) {
    const base = PHASE_NAMES.findLast(([from]) => time >= from)?.[1] ?? "Tiefnacht";
    const isTaken = (name: string) => this.studio.home.phases.some((phase) => phase.name === name);
    let name = base;
    for (let number = 2; isTaken(name); number++) name = `${base} ${number}`;
    return name;
  }
}
