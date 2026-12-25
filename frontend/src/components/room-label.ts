import { css, html, nothing } from "lit";
import { customElement, property, query } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { styleMap } from "lit/directives/style-map.js";
import { translate } from "../core/dom";
import { roundToTenCentimeters } from "../core/numbers";
import { grabbable, type GrabOptions } from "../gestures/grabbable";
import { RoomDrag } from "../gestures/room-drag";
import { areaOf } from "../home/outline";
import type { Room } from "../home/types";
import { hasRoomForBin, type Box, type Size } from "../scene/label-layout";
import "./editable-name";
import { ICONS } from "./icons";
import { MarkElement, markStyles } from "./mark-element";
import { baseStyles, binStyles } from "./shared-styles";
import { temperatureLabel, temperatureStyles } from "./temperature";

const DRAG_STARTS_AFTER = 6;

const metersText = (value: number) => value.toLocaleString("de", { maximumFractionDigits: 2 });

const roomSizeText = ({ shape, width, depth }: Room) =>
  shape
    ? `${metersText(roundToTenCentimeters(areaOf(shape)))} m²`
    : `${metersText(width)} × ${metersText(depth)} m`;

@customElement("circadia-room-label")
export class RoomLabel extends MarkElement {
  static override styles = [
    baseStyles,
    binStyles,
    markStyles,
    temperatureStyles,
    css`
      .label {
        display: flex;
        align-items: center;
        gap: 9px;
        height: 40px;
        padding: 0 16px;
        border: 1px solid var(--border);
        border-radius: 999px;
        background: var(--glass);
        font-weight: 620;
        white-space: nowrap;
        cursor: pointer;
        touch-action: none;
      }
      .label:hover {
        border-color: #ffffff8c;
      }
      .label.home {
        cursor: text;
      }
      .label.home:hover circadia-editable-name:not([editing]) {
        text-decoration: underline dotted 1.5px #ffffffb0;
        text-underline-offset: 4px;
      }
      .size {
        color: var(--text-soft);
        font-weight: 450;
      }
      .label.typing {
        z-index: 7;
        background: #12141ff2;
      }
      .label.held {
        background: var(--text);
        color: var(--text-dark);
      }
      .label.held .size {
        color: #14161fb0;
      }
      .label.dim {
        height: 34px;
        padding: 0 13px;
        color: #ffffffc4;
        font-size: 13.5px;
        font-weight: 520;
      }
      .bin {
        position: absolute;
        top: 0;
        left: calc(100% + 6px);
      }
      .bin.flipped {
        right: calc(100% + 6px);
        left: auto;
      }
    `,
  ];

  @property({ attribute: false }) room!: Room;
  @property({ attribute: false }) box!: Box;
  @query(".label") private readonly label!: HTMLElement;
  private readonly gestures: GrabOptions = {
    startsAfter: DRAG_STARTS_AFTER,
    press: (event) => this.press(event),
    begin: (start) => this.beginDrag(start),
    tap: () => this.tap(),
  };

  protected override firstUpdated() {
    new ResizeObserver(() => {
      const { offsetWidth: width, offsetHeight: height } = this.label;
      this.dispatchEvent(new CustomEvent<Size>("label-resized", { detail: { width, height } }));
    }).observe(this.label);
  }

  override render() {
    const { room, box, studio, rig } = this;
    const { drag, arranging, navigation, isAtHome } = studio;
    const isShown = rig.hasLanded && (isAtHome || room !== studio.view.room);
    const isHeld = drag?.kind === "room" && drag.room === room;
    const isTyping = this.isTyping;
    return html`
      <div
        class=${classMap({
          ...this.markClasses({ isShown, isHeld }),
          label: true,
          dim: !isAtHome,
          typing: isTyping,
        })}
        role="button"
        title="Umbenennen"
        tabindex=${isShown && !isTyping ? 0 : -1}
        style=${styleMap({ transform: translate(box.x, box.y) })}
        ${grabbable(this.gestures)}
        @pointerenter=${this.enter}
        @pointerleave=${this.leave}
        @keydown=${this.handleKey}
      >
        <circadia-editable-name
          .value=${room.name}
          .editing=${isTyping}
          @renamed=${({ detail }: CustomEvent<string>) => arranging.renameRoom(room, detail)}
          @editing-ended=${() => navigation.stopRenaming()}
        ></circadia-editable-name>
        ${isTyping || isHeld ? nothing : temperatureLabel(studio, room)}
        ${isHeld && drag.grip ? html`<span class="size">${roomSizeText(room)}</span>` : nothing}
        ${
          isTyping
            ? html`<button
                class="bin ${hasRoomForBin(rig, box) ? "" : "flipped"}"
                tabindex="-1"
                aria-label="Raum entfernen"
                title="Raum entfernen"
                @pointerdown=${(event: Event) => event.preventDefault()}
                @mousedown=${(event: Event) => event.preventDefault()}
                @click=${() => arranging.removeRoom(room)}
              >
                ${ICONS.bin}
              </button>`
            : nothing
        }
      </div>
    `;
  }

  private get isTyping() {
    const { view, isAtHome } = this.studio;
    return isAtHome && view.renamingRoom === this.room;
  }

  private press(event: PointerEvent) {
    if (this.isTyping) return false;
    this.label.focus({ preventScroll: true });
    return event.button === 0;
  }

  private beginDrag(start: { x: number; y: number }) {
    const { studio, rig, room } = this;
    if (!studio.isAtHome || studio.drag) return null;
    rig.stop();
    return studio.begin(new RoomDrag(studio, rig.projection, room, start));
  }

  private tap() {
    const { navigation, isAtHome } = this.studio;
    if (isAtHome) navigation.startRenaming(this.room);
    else navigation.showRoom(this.room);
  }

  private handleKey(event: KeyboardEvent) {
    if (event.key === "Enter") this.studio.navigation.showRoom(this.room);
  }

  private enter() {
    const { view, navigation, drag, isAtHome } = this.studio;
    view.hoveredRoom = this.room;
    if (isAtHome && !drag) navigation.highlight({ kind: "grips", room: this.room });
  }

  private leave() {
    const { view, navigation, drag } = this.studio;
    if (view.hoveredRoom === this.room) view.hoveredRoom = null;
    if (!drag && !this.isTyping) navigation.highlight(null);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-room-label": RoomLabel;
  }
}
