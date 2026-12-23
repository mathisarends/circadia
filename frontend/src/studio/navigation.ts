import type { Lamp, Room } from "../home/types";
import type { Studio } from "./studio";
import type { Highlight, View } from "./view";

const FLASH_LASTS_MS = 420;

export class Navigation {
  constructor(private readonly studio: Studio) {}

  showHome() {
    this.show("home", this.studio.view.room);
  }

  showRoom(room: Room) {
    this.show("room", room);
  }

  chooseLamp(lamp: Lamp | null) {
    const { view, hints } = this.studio;
    view.lamp = lamp;
    if (lamp) {
      hints.lampWasTapped = true;
      view.phaseId = null;
    }
    this.studio.changed();
  }

  stepBack() {
    const { view, isAtHome } = this.studio;
    if (view.phaseId) view.phaseId = null;
    else if (view.lamp) view.lamp = null;
    else if (!isAtHome) this.showHome();
    this.studio.changed();
  }

  highlight(highlight: Highlight | null) {
    this.studio.view.highlight = highlight;
    this.studio.changed();
  }

  flashRoom(room: Room) {
    const flash: Highlight = { kind: "grips", room };
    this.highlight(flash);
    setTimeout(() => {
      if (this.studio.view.highlight === flash) this.highlight(null);
    }, FLASH_LASTS_MS);
  }

  startRenaming(room: Room) {
    this.studio.view.renamingRoom = room;
    if (this.studio.isAtHome) this.highlight({ kind: "grips", room });
    this.studio.changed();
  }

  stopRenaming() {
    this.studio.view.renamingRoom = null;
    if (!this.studio.drag) this.highlight(null);
  }

  private show(level: View["level"], room: Room) {
    const { view, live } = this.studio;
    if (level === "home" || room !== view.room) live.show(null);
    Object.assign(view, {
      level,
      room,
      lamp: null,
      hoveredLamp: null,
      phaseId: null,
      renamingRoom: null,
      highlight: null,
    } satisfies Partial<View>);
    this.studio.changed();
  }
}
