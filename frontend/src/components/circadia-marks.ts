import { css, html } from "lit";
import { customElement, property } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";
import { sortedById } from "../core/collections";
import type { Room } from "../home/types";
import { labelBoxesAtHome, labelBoxInMiddle, type Box, type Size } from "../scene/label-layout";
import "./circadia-door-mark";
import "./circadia-lamp-mark";
import "./circadia-room-label";
import "./circadia-sensor-mark";
import { StudioElement } from "./studio-element";

const UNMEASURED: Size = { width: 0, height: 0 };

@customElement("circadia-marks")
export class Marks extends StudioElement {
  static override styles = css`
    :host {
      position: absolute;
      inset: 0;
      display: block;
      overflow: hidden;
      pointer-events: none;
    }
  `;

  @property({ attribute: false }) measureObstacle: () => Box | null = () => null;
  protected override readonly followsCamera = true;
  private readonly labelSizes = new WeakMap<Room, Size>();

  override render() {
    const { rooms, doors } = this.studio.home;
    const boxes = this.labelBoxes;
    const idOf = ({ id }: { id: string }) => id;
    return html`
      ${repeat(
        rooms,
        idOf,
        (room) =>
          html`<circadia-room-label
            id=${room.id}
            .room=${room}
            .box=${boxes.get(room)}
            @label-resized=${({ detail }: CustomEvent<Size>) => this.rememberSize(room, detail)}
          ></circadia-room-label>`,
      )}
      ${repeat(
        sortedById(doors),
        idOf,
        (door) => html`<circadia-door-mark id=${door.id} .door=${door}></circadia-door-mark>`,
      )}
      ${repeat(
        sortedById(rooms.flatMap(({ lamps }) => lamps)),
        idOf,
        (lamp) => html`<circadia-lamp-mark id=${lamp.id} .lamp=${lamp}></circadia-lamp-mark>`,
      )}
      ${repeat(
        sortedById(rooms.flatMap(({ sensors }) => sensors)),
        idOf,
        (sensor) => html`<circadia-sensor-mark id=${sensor.id} .sensor=${sensor}></circadia-sensor-mark>`,
      )}
    `;
  }

  private get labelBoxes(): Map<Room, Box> {
    const { studio, rig } = this;
    const { rooms } = studio.home;
    const sizeOf = (room: Room) => this.labelSizes.get(room) ?? UNMEASURED;
    if (studio.isAtHome) return labelBoxesAtHome(rig, rooms, sizeOf, this.measureObstacle());
    return new Map(rooms.map((room) => [room, labelBoxInMiddle(rig, room, sizeOf(room))]));
  }

  private rememberSize(room: Room, size: Size) {
    this.labelSizes.set(room, size);
    this.requestUpdate();
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-marks": Marks;
  }
}
