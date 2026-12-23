import { Delay } from "../core/delay";
import type { Studio } from "./studio";

const WARNING_LASTS_MS = 8000;

export interface Notice {
  text: string;
  reason: string | null;
}

export class Notices {
  private readonly ending = new Delay();
  private warning: Notice | null = null;
  private isOffline = false;

  constructor(private readonly studio: Studio) {}

  get shown(): Notice | null {
    return this.isOffline ? { text: "Keine Verbindung", reason: null } : this.warning;
  }

  warn(text: string, reason: string) {
    this.warning = { text, reason };
    this.ending.start(WARNING_LASTS_MS, () => this.dismiss());
    this.studio.changed();
  }

  dismiss() {
    this.warning = null;
    this.studio.changed();
  }

  showOffline(isOffline: boolean) {
    this.isOffline = isOffline;
    this.studio.changed();
  }
}
