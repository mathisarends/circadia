import { css, html, nothing } from "lit";
import { customElement, property } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { styleMap } from "lit/directives/style-map.js";
import { Delay } from "../core/delay";
import { shiftIntoWidth, translate } from "../core/dom";
import { grabbable } from "../gestures/grabbable";
import { LAMP_HEIGHTS } from "../home/measures";
import type { Lamp, LampKind, Light } from "../home/types";
import { lampLight, lightText } from "../light/course";
import "./circadia-light-ring";
import { RING_NEEDS, ringButtonStyles } from "./circadia-light-ring";
import { deviceGestures, handleDeviceKey } from "./device-gestures";
import { LAMP_ICONS } from "./icons";
import { MarkElement, markStyles } from "./mark-element";
import { baseStyles } from "./shared-styles";

const HOVER_LINGERS_MS = 180;
const ROOM_FOR_RING_TEXT = 185;
const KIND_TEXT: Record<LampKind, string> = {
  ceiling: "Hängt an der Decke",
  table: "Steht auf einem Tisch",
  floor: "Steht auf dem Boden",
};

@customElement("circadia-lamp-mark")
export class LampMark extends MarkElement {
  static override styles = [
    baseStyles,
    ringButtonStyles,
    markStyles,
    css`
      .lamp {
        z-index: 3;
        width: 56px;
        height: 56px;
        margin: -28px 0 0 -28px;
        border-radius: 50%;
        cursor: move;
        touch-action: none;
      }
      .lamp.chosen {
        z-index: 4;
      }
      .lamp.home {
        width: 40px;
        height: 40px;
        margin: -20px 0 0 -20px;
      }
      .lamp::before {
        content: "";
        position: absolute;
        inset: 5px;
        border: 2px solid #fff;
        border-radius: 50%;
        opacity: 0;
        transition:
          opacity 0.18s,
          inset 0.18s;
      }
      .lamp:hover::before,
      .lamp:focus-visible::before {
        inset: 1px;
        opacity: 0.8;
      }
      .lamp:focus-visible {
        outline: none;
      }
      .lamp.inviting::before {
        animation: invite 2.2s ease-in-out infinite;
      }
      @keyframes invite {
        0%,
        100% {
          inset: 10px;
          opacity: 0.12;
        }
        50% {
          inset: -3px;
          opacity: 0.95;
        }
      }
      circadia-light-ring {
        z-index: 2;
      }
      circadia-light-ring[held] {
        z-index: 4;
      }
      circadia-light-ring.off {
        visibility: hidden;
      }
    `,
  ];

  @property({ attribute: false }) lamp!: Lamp;
  private readonly hover = new Delay();

  override render() {
    const { lamp, studio, rig } = this;
    const { view, hints, simulation, drag, isAtHome, shownPhase } = studio;
    const room = studio.home.roomOf(lamp);
    if (!room) return nothing;
    const { x, y } = rig.projection.project(lamp.x, LAMP_HEIGHTS[lamp.kind], lamp.z);
    const isShown = rig.hasLanded && (isAtHome || room === view.room);
    const isHeld = drag?.kind === "device" && drag.device === lamp;
    const isInviting =
      isShown &&
      !isAtHome &&
      !hints.lampWasTapped &&
      lamp === room.lamps[0] &&
      simulation.doorSensorState === "ok";
    const light = lampLight(room.draft[shownPhase.id], lamp);
    return html`
      ${this.renderRing(x, y, light, isShown)}
      <div
        class=${classMap({
          ...this.markClasses({ isShown, isHeld }),
          lamp: true,
          chosen: lamp === view.lamp,
          inviting: isInviting,
        })}
        role="slider"
        tabindex=${isShown ? 0 : -1}
        aria-label=${lamp.name}
        aria-valuemin="1"
        aria-valuemax="100"
        aria-valuenow=${Math.round(light.brightness)}
        aria-valuetext=${lightText(light)}
        style=${styleMap({ transform: translate(x, y) })}
        ${grabbable(deviceGestures(studio, rig.projection, lamp, { press: this.press, tap: this.tap }))}
        @keydown=${(event: KeyboardEvent) => handleDeviceKey(studio, lamp, event, this.tap)}
        @pointerenter=${this.enter}
        @pointerleave=${this.leave}
      ></div>
    `;
  }

  private renderRing(x: number, y: number, light: Light, isShown: boolean) {
    const { lamp, studio, rig } = this;
    const { view, drag, arranging, shownPhase } = studio;
    const isPulled = drag?.kind === "light" && !drag.isOnStrip && drag.lamp === lamp;
    const isChosen = lamp === view.lamp;
    const isOpen = isShown && (isPulled || (!drag && (isChosen || lamp === view.hoveredLamp)));
    return html`
      <circadia-light-ring
        class=${classMap({ off: !isShown })}
        .target=${{ lamp, phaseId: shownPhase.id, isOnStrip: false }}
        .light=${light}
        .caption=${`${lamp.name}, ${shownPhase.name}`}
        .open=${isOpen}
        .low=${y < ROOM_FOR_RING_TEXT}
        style=${styleMap({
          transform: translate(x, y),
          "--shift": `${shiftIntoWidth(x, RING_NEEDS, rig.projection.width)}px`,
        })}
        @pointerenter=${this.stay}
        @pointerleave=${this.leave}
      >
        ${
          isOpen && isChosen && !drag
            ? html`<button
                class="ring-button"
                title=${KIND_TEXT[lamp.kind]}
                aria-label=${KIND_TEXT[lamp.kind]}
                @click=${() => arranging.changeLampKind(lamp)}
              >
                ${LAMP_ICONS[lamp.kind]}
              </button>`
            : nothing
        }
      </circadia-light-ring>
    `;
  }

  private readonly press = (event: PointerEvent) => {
    (event.currentTarget as HTMLElement).focus({ preventScroll: true });
  };

  private readonly tap = () => {
    const { lamp, studio } = this;
    const { home, view, navigation, isAtHome } = studio;
    const room = home.roomOf(lamp)!;
    if (!isAtHome && room === view.room) return navigation.chooseLamp(view.lamp === lamp ? null : lamp);
    navigation.showRoom(room);
    navigation.chooseLamp(lamp);
  };

  private enter(event: PointerEvent) {
    if (event.pointerType !== "mouse" || this.studio.drag) return;
    this.hover.cancel();
    this.setHovered(this.lamp);
  }

  private stay(event: PointerEvent) {
    if (event.pointerType === "mouse" && !this.studio.drag) this.hover.cancel();
  }

  private leave() {
    this.hover.start(HOVER_LINGERS_MS, () => {
      if (this.studio.view.hoveredLamp === this.lamp) this.setHovered(null);
    });
  }

  private setHovered(lamp: Lamp | null) {
    this.studio.view.hoveredLamp = lamp;
    this.studio.changed();
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-lamp-mark": LampMark;
  }
}
