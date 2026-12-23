import type { Room } from "../home/types";
import type { Studio } from "./studio";

const LASTS_MS = 300000;

export class LiveRoom {
  room: Room | null = null;
  private until = 0;

  constructor(private readonly studio: Studio) {}

  show(room: Room | null) {
    this.room = room;
    this.keepOn();
    this.studio.changed();
  }

  toggle(room: Room) {
    this.show(this.room === room ? null : room);
  }

  keepOn() {
    this.until = performance.now() + LASTS_MS;
  }

  advance(now: number) {
    if (this.room && now > this.until) this.show(null);
  }
}
