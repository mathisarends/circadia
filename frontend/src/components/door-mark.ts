import { css, html } from "lit";
import { customElement, property, query } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { styleMap } from "lit/directives/style-map.js";
import { translate } from "../core/dom";
import { DoorDrag, doorEndsOnScreen, nudgeDoor } from "../gestures/door-drag";
import { distanceBetween } from "../gestures/drag";
import { grabbable, type GrabOptions } from "../gestures/grabbable";
import { roomsBeside } from "../home/doors";
import type { Door, Room } from "../home/types";
import { ICONS } from "./icons";
import { MarkElement, markStyles } from "./mark-element";
import { baseStyles, binStyles } from "./shared-styles";

const BIN_GAP = 8;
const BIN_SIZE = 38;
const BIN_NEEDS = 48;

const doorText = ([first, second]: Room[]) =>
  second ? `Tür zwischen ${first.name} und ${second.name}` : `Tür von ${first.name} nach draußen`;

@customElement("circadia-door-mark")
export class DoorMark extends MarkElement {
  static override styles = [
    baseStyles,
    binStyles,
    markStyles,
    css`
      .door {
        z-index: 2;
        width: 0;
        height: 0;
      }
      .door:hover,
      .door:focus-within {
        z-index: 5;
      }
      .bar {
        position: absolute;
        height: 26px;
        cursor: move;
        touch-action: none;
      }
      .bar::before {
        content: "";
        position: absolute;
        inset: 10px 1px;
        border-radius: 3px;
        background: var(--text);
        opacity: 0;
        transition:
          opacity 0.15s,
          inset 0.15s,
          background 0.15s;
      }
      .near .bar::before {
        opacity: 0.6;
      }
      .bar:hover::before,
      .bar:focus::before,
      .held .bar::before {
        inset: 8px 0;
        background: var(--accent);
        opacity: 1;
      }
      .bar:focus-visible {
        outline: none;
      }
      .bin {
        position: absolute;
        top: -19px;
        display: none;
      }
      .door:focus-within:not(.held) .bin {
        display: grid;
      }
    `,
  ];

  @property({ attribute: false }) door!: Door;
  @query(".bar") private readonly bar!: HTMLElement;
  private readonly gestures: GrabOptions = {
    press: () => this.bar.focus({ preventScroll: true }),
    begin: (start) => {
      const { studio, rig, door } = this;
      rig.stop();
      return studio.begin(new DoorDrag(studio, rig.projection, door, start));
    },
  };

  protected override updated() {
    const isFocused = this.shadowRoot!.activeElement !== null;
    if (this.studio.view.focusedDoor === this.door && !isFocused) this.bar.focus({ preventScroll: true });
  }

  override render() {
    const { door, studio, rig } = this;
    const { home, view, drag, isAtHome, arranging } = studio;
    const beside = roomsBeside(home.rooms, door);
    const isShown = rig.hasLanded && (isAtHome || beside.includes(view.room));
    const isHeld = drag?.kind === "door" && drag.door === door;
    const isNear = view.highlight?.kind === "grips" && beside.includes(view.highlight.room);
    const [from, to] = doorEndsOnScreen(rig.projection, door);
    const x = (from.x + to.x) / 2;
    const reach = Math.abs(to.x - from.x) / 2 + BIN_GAP;
    const hasRoomForBin = x + reach + BIN_NEEDS <= rig.projection.width;
    const angle = Math.atan2(to.y - from.y, to.x - from.x);
    return html`
      <div
        class=${classMap({
          ...this.markClasses({ isShown, isHeld }),
          door: true,
          near: isNear || !isAtHome,
        })}
        style=${styleMap({ transform: translate(x, (from.y + to.y) / 2) })}
        @pointerenter=${() => this.setHovered(true)}
        @pointerleave=${() => this.setHovered(false)}
        @focusin=${() => this.setFocused(true)}
        @focusout=${() => this.setFocused(false)}
      >
        <button
          class="bar"
          title="Ziehen verschiebt die Tür"
          aria-label=${beside.length ? doorText(beside) : "Tür"}
          tabindex=${isShown ? 0 : -1}
          style=${styleMap({
            width: `${distanceBetween(from, to).toFixed(1)}px`,
            transform: `translate(-50%, -50%) rotate(${angle.toFixed(4)}rad)`,
          })}
          ${grabbable(this.gestures)}
          @keydown=${this.handleKey}
        ></button>
        <button
          class="bin"
          tabindex="-1"
          aria-label="Tür entfernen"
          title="Tür entfernen"
          style=${styleMap({ left: `${hasRoomForBin ? reach : -reach - BIN_SIZE}px` })}
          @pointerdown=${(event: Event) => event.preventDefault()}
          @click=${() => arranging.removeDoor(door)}
        >
          ${ICONS.bin}
        </button>
      </div>
    `;
  }

  private handleKey(event: KeyboardEvent) {
    if (!event.key.startsWith("Arrow")) return;
    event.preventDefault();
    nudgeDoor(this.studio, this.rig.projection, this.door, event.key);
  }

  private setHovered(isHovered: boolean) {
    const { view } = this.studio;
    if (isHovered) view.hoveredDoor = this.door;
    else if (view.hoveredDoor === this.door) view.hoveredDoor = null;
  }

  private setFocused(isFocused: boolean) {
    const { view } = this.studio;
    if (isFocused) view.focusedDoor = this.door;
    else if (view.focusedDoor === this.door) view.focusedDoor = null;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-door-mark": DoorMark;
  }
}
