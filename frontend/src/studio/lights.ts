import { clockNow, wrapMinutes } from "../core/clock";
import type { Lamp, Light, Room } from "../home/types";
import { averageLight, courseLight, fadeOf, lightIn, phaseLength } from "../light/course";
import type { Studio } from "./studio";

export type LightAt = (time: number) => Light;

export interface SwitchedLight extends Light {
  isOn: boolean;
}

export class Lights {
  constructor(private readonly studio: Studio) {}

  draft(room: Room, lamp: Lamp | null, time = this.studio.shownTime): Light {
    return courseLight(this.studio.home.phases, (phaseId) => lightIn(room.draft[phaseId], room, lamp), time);
  }

  readonly wholeHome: LightAt = (time) =>
    averageLight(this.studio.home.roomsWithLamps.map((room) => this.draft(room, null, time)));

  courseOf(room: Room, lamp: Lamp | null = null): LightAt {
    return (time) => this.draft(room, lamp, time);
  }

  get shownCourse(): LightAt {
    const { view, focusedLamp, isAtHome } = this.studio;
    return isAtHome ? this.wholeHome : this.courseOf(view.room, focusedLamp);
  }

  get allCourses(): LightAt[] {
    const { home, view, isAtHome } = this.studio;
    if (isAtHome) return [this.wholeHome, ...home.roomsWithLamps.map((room) => this.courseOf(room))];
    return [null, ...view.room.lamps].map((lamp) => this.courseOf(view.room, lamp));
  }

  pictured(room: Room, lamp: Lamp): SwitchedLight {
    const { player, live, home, link } = this.studio;
    if (player.previewTime !== null || live.room === room) return { ...this.draft(room, lamp), isOn: true };
    const reported = link.reportedLight(lamp);
    if (reported) return reported;
    const light = courseLight(
      home.appliedPhases,
      (phaseId) => lightIn(room.applied[phaseId], room, lamp),
      clockNow(),
    );
    return { ...light, isOn: room.isLit };
  }

  ofPhase(phaseId: string): Light {
    const { home, view, focusedLamp, isAtHome } = this.studio;
    if (!isAtHome) return lightIn(view.room.draft[phaseId], view.room, focusedLamp);
    return averageLight(home.roomsWithLamps.map((room) => lightIn(room.draft[phaseId], room)));
  }

  timeOfFullLight(phaseIndex: number) {
    const { home, shownTime, shownPhaseIndex } = this.studio;
    const { start } = home.phases[phaseIndex];
    const fade = fadeOf(home.phases, phaseIndex);
    const isAlreadyThere = shownPhaseIndex === phaseIndex && wrapMinutes(shownTime - start) >= fade;
    return isAlreadyThere
      ? shownTime
      : wrapMinutes(start + (fade + phaseLength(home.phases, phaseIndex)) / 2);
  }
}
