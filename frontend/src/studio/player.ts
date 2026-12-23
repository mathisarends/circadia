import { DAY_MINUTES, wrapMinutes } from "../core/clock";
import { clamp } from "../core/numbers";
import type { Studio } from "./studio";

const DAY_LASTS_MS = 30000;

interface Film {
  startedAt: number;
  fromTime: number;
}

export class Player {
  previewTime: number | null = null;
  returnedToNowAt = -Infinity;
  private film: Film | null = null;

  constructor(private readonly studio: Studio) {}

  get isPlaying() {
    return this.film !== null;
  }

  showTime(time: number) {
    this.stop();
    this.previewTime = clamp(Math.round(wrapMinutes(time)), 0, DAY_MINUTES - 1);
    this.studio.live.keepOn();
    this.studio.changed();
  }

  returnToNow() {
    this.stop();
    if (this.previewTime !== null) this.returnedToNowAt = performance.now();
    this.previewTime = null;
    this.studio.changed();
  }

  start() {
    const { studio } = this;
    this.film = { startedAt: performance.now(), fromTime: studio.shownTime };
    studio.navigation.chooseLamp(null);
    studio.view.phaseId = null;
  }

  stop() {
    if (!this.film) return;
    this.film = null;
    this.studio.changed();
  }

  toggle() {
    if (this.film) this.stop();
    else this.start();
  }

  advance(now: number) {
    if (!this.film) return;
    const share = (now - this.film.startedAt) / DAY_LASTS_MS;
    this.studio.live.keepOn();
    if (share >= 1) return this.returnToNow();
    this.previewTime = wrapMinutes(this.film.fromTime + share * DAY_MINUTES);
    this.studio.changed();
  }
}
