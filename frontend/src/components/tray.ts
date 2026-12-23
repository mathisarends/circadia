import { css, html, nothing, type TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { repeat } from "lit/directives/repeat.js";
import { DeviceDrag } from "../gestures/device-drag";
import { DoorDrag } from "../gestures/door-drag";
import type { Drag, ScreenPoint } from "../gestures/drag";
import { grabbable } from "../gestures/grabbable";
import { RoomDrag } from "../gestures/room-drag";
import { isLamp, type Device, type WaitingRoom } from "../home/types";
import { ICONS, LAMP_ICONS } from "./icons";
import { baseStyles, buttonStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

interface TrayItem {
  id: string;
  text: string;
  icon: TemplateResult;
  begin(start: ScreenPoint, event: PointerEvent): Drag | null;
  add(): void;
}

@customElement("circadia-tray")
export class Tray extends StudioElement {
  static override styles = [
    baseStyles,
    buttonStyles,
    css`
      :host {
        position: absolute;
        top: 86px;
        right: 24px;
        display: grid;
        align-content: start;
        justify-items: end;
        gap: 10px;
        min-width: 152px;
        min-height: 102px;
        pointer-events: none;
        transition: opacity 0.15s;
      }
      :host([at-home]) {
        top: 20px;
      }
      .pill {
        border: 1.5px dashed #ffffff73;
        cursor: grab;
        pointer-events: auto;
        touch-action: none;
      }
      .pill > * {
        pointer-events: none;
      }
      .pill.covered {
        opacity: 0;
      }
      .dropzone {
        position: absolute;
        inset: 0;
        display: grid;
        place-items: center;
        border: 1.5px dashed #ffffff66;
        border-radius: 22px;
        background: #10121cd9;
        font-weight: 620;
      }
      .dropzone.over {
        border-color: var(--accent);
        background: #2b2110f0;
        color: var(--accent);
      }
      @media (max-width: 620px) {
        :host,
        :host([at-home]) {
          top: auto;
          right: 14px;
          bottom: calc(var(--day-height, 220px) + 12px);
          display: flex;
          flex-wrap: wrap-reverse;
          justify-content: flex-end;
          width: 214px;
          min-height: 46px;
        }
        :host([ringed]) {
          opacity: 0;
        }
        :host([ringed]) .pill {
          pointer-events: none;
        }
        .pill {
          justify-content: center;
          width: 46px;
          padding: 0;
        }
        .pill span {
          display: none;
        }
      }
    `,
  ];

  private spare: Device[] = [];
  private waitingRooms: WaitingRoom[] = [];

  override connectedCallback() {
    super.connectedCallback();
    this.studio.measureDropZone = () => this.getBoundingClientRect();
  }

  protected override willUpdate() {
    const { studio } = this;
    if (!studio.drag) {
      this.spare = studio.home.spare.filter((device) => this.fitsHere(device));
      this.waitingRooms = [...studio.home.waitingRooms];
    }
    this.toggleAttribute("at-home", studio.isAtHome);
    this.toggleAttribute(
      "ringed",
      studio.home.phases.some((phase) => studio.isPhaseRingOpen(phase)),
    );
  }

  override render() {
    const { dropZone } = this;
    return html`
      ${
        dropZone
          ? html`<div class=${classMap({ dropzone: true, over: dropZone.isOver })}>${dropZone.text}</div>`
          : nothing
      }
      ${repeat(
        this.items,
        ({ id }) => id,
        (item) => this.renderItem(item, dropZone !== null),
      )}
    `;
  }

  private renderItem({ text, icon, begin, add }: TrayItem, isCovered: boolean) {
    return html`
      <button
        class=${classMap({ pill: true, covered: isCovered })}
        aria-label="${text} hinzufügen"
        ${grabbable({ begin: (start, _, event) => begin(start, event), tap: add })}
        @click=${({ detail }: MouseEvent) => {
          const isFromKeyboard = detail === 0;
          if (isFromKeyboard) add();
        }}
      >
        ${icon}<span>${text}</span>
      </button>
    `;
  }

  private get dropZone() {
    const { drag } = this.studio;
    if (drag?.kind === "device") return { text: "Weglegen", isOver: drag.isOut };
    if (drag?.kind === "door" || (drag?.kind === "room" && !drag.grip))
      return { text: "Löschen", isOver: drag.isOut };
    return null;
  }

  private get items(): TrayItem[] {
    const { arranging, isAtHome } = this.studio;
    const devices = this.spare.map((device) => ({
      id: device.id,
      text: device.name,
      icon: isLamp(device) ? LAMP_ICONS[device.kind] : ICONS.sensor,
      begin: (start: ScreenPoint) => this.bringDevice(device, start),
      add: () => arranging.addSpareDevice(device),
    }));
    const door: TrayItem = {
      id: "door",
      text: "Tür",
      icon: ICONS.door,
      begin: (start) => this.bringDoor(start),
      add: () => arranging.addDoor(),
    };
    const room: TrayItem = {
      id: "room",
      text: "Raum",
      icon: ICONS.room,
      begin: (start, event) => this.bringRoom(start, event.pointerType === "mouse"),
      add: () => arranging.addEmptyRoom(),
    };
    const waitingRooms = this.waitingRooms.map((waiting) => ({
      id: waiting.id,
      text: waiting.name,
      icon: ICONS.room,
      begin: (start: ScreenPoint) => this.bringWaitingRoom(waiting, start),
      add: () => arranging.addWaitingRoom(waiting),
    }));
    return isAtHome ? [...devices, ...waitingRooms, door, room] : [...devices, door];
  }

  private fitsHere(device: Device) {
    const { view, isAtHome } = this.studio;
    return isAtHome || !isLamp(device) || device.roomId === view.room.id;
  }

  private bringDevice(device: Device, start: ScreenPoint) {
    const { studio, rig } = this;
    const undo = studio.home.remember();
    studio.arranging.placeSpareDevice(device);
    return studio.begin(new DeviceDrag(studio, rig.projection, device, start, { undo, isNew: true }));
  }

  private bringDoor(start: ScreenPoint) {
    const { studio, rig } = this;
    const { home, arranging } = studio;
    const door = arranging.newDoorAt(rig.projection.floorPointAt(start));
    if (!door) return null;
    const undo = home.remember();
    home.doors.push(door);
    rig.stop();
    return studio.begin(new DoorDrag(studio, rig.projection, door, start, { undo, isNew: true }));
  }

  private bringWaitingRoom(waiting: WaitingRoom, start: ScreenPoint) {
    const { studio, rig } = this;
    const { home, arranging } = studio;
    rig.stop();
    const drag = new RoomDrag(studio, rig.projection, arranging.roomFrom(waiting), start, { isNew: true });
    home.bringBack(waiting);
    return studio.begin(drag);
  }

  private bringRoom(start: ScreenPoint, isNamedAfterwards: boolean) {
    const { studio, rig } = this;
    const room = studio.arranging.newRoom();
    rig.stop();
    return studio.begin(
      new RoomDrag(studio, rig.projection, room, start, { isNew: true, isNamedAfterwards }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-tray": Tray;
  }
}
