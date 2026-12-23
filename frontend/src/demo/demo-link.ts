import type { Room, Sensor } from "../home/types";
import type { HomeLink } from "../studio/home-link";
import type { Studio } from "../studio/studio";
import { forgetHome, loadHome, saveHome } from "./storage";

export class DemoLink implements HomeLink {
  readonly isDemo = true;
  readonly savedHome = loadHome();
  private studio!: Studio;

  start(studio: Studio) {
    this.studio = studio;
    Object.assign(studio.home.occupiedRoom, { isLit: true, lastMotionAt: performance.now() });
  }

  save() {
    saveHome(this.studio.home.toSaved());
  }

  advance(now: number) {
    const { home } = this.studio;
    for (const room of home.rooms)
      if (room.isLit && room !== home.occupiedRoom && now - room.lastMotionAt >= room.holdSeconds * 1000) {
        room.isLit = false;
        this.studio.changed();
      }
  }

  reportedLight() {
    return null;
  }

  reportMotion(sensor: Sensor) {
    const { home, simulation } = this.studio;
    Object.assign(home.roomOf(sensor)!, { isLit: true, lastMotionAt: performance.now() });
    simulation.pulse(sensor);
  }

  leaveRoom(room: Room) {
    room.lastMotionAt = performance.now() - room.holdSeconds * 1000;
  }

  startOver() {
    forgetHome();
    location.reload();
  }
}
