import { isSame } from "../core/collections";
import type { Light } from "../home/types";
import type { Client, RoomId } from "./generated/src";

const SHOWS_EVERY_MS = 100;

export class LivePreview {
  private readonly life = new AbortController();
  private isHeld = false;
  private isSending = false;
  private shown: Record<string, Light> | null = null;
  private shownAt = 0;

  constructor(
    private readonly api: Pick<Client, "preview">,
    readonly roomId: RoomId,
    private readonly lost: () => void,
  ) {
    void this.hold();
  }

  async show(lights: Record<string, Light>, now: number) {
    const isTooSoon = now - this.shownAt < SHOWS_EVERY_MS;
    if (!this.isHeld || this.isSending || isTooSoon || isSame(lights, this.shown)) return;
    this.isSending = true;
    this.shown = lights;
    this.shownAt = now;
    try {
      await this.api.preview.show({ roomId: this.roomId, lights }, { signal: this.life.signal });
    } catch {
      this.shown = null;
    }
    this.isSending = false;
  }

  end() {
    this.life.abort();
  }

  private async hold() {
    try {
      const { signal } = this.life;
      for await (const _ of await this.api.preview.hold({ roomId: this.roomId }, { signal })) {
        this.isHeld = true;
        this.shown = null;
      }
    } catch (error) {
      if (!this.life.signal.aborted) console.info("Die Vorschau wurde beendet.", error);
    }
    this.isHeld = false;
    if (!this.life.signal.aborted) this.lost();
  }
}
