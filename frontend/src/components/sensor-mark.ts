import { css, html, nothing } from "lit";
import { customElement, property, query } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { styleMap } from "lit/directives/style-map.js";
import { shiftIntoWidth, translate } from "../core/dom";
import { grabbable } from "../gestures/grabbable";
import type { Sensor } from "../home/types";
import type { DoorSensorState } from "../studio/simulation";
import { deviceGestures, handleDeviceKey } from "./device-gestures";
import { MarkElement, markStyles } from "./mark-element";
import { baseStyles } from "./shared-styles";

const CARD_EDGE_GAP = 10;
const REPAIR_TEXT: Record<Exclude<DoorSensorState, "ok">, string> = {
  dead: "Still seit gestern",
  waiting: "Geh einmal vorbei",
  fixed: "Wieder da",
};

@customElement("circadia-sensor-mark")
export class SensorMark extends MarkElement {
  static override styles = [
    baseStyles,
    markStyles,
    css`
      .sensor {
        --size: 44px;
        --dot: 10px;
        z-index: 3;
        width: var(--size);
        height: var(--size);
        margin: calc(var(--size) / -2) 0 0 calc(var(--size) / -2);
        cursor: move;
        touch-action: none;
      }
      .sensor.home {
        --size: 32px;
        --dot: 7px;
      }
      .dot {
        display: grid;
        place-items: center;
        width: 100%;
        height: 100%;
        border-radius: 50%;
        cursor: move;
      }
      .dot::before {
        content: "";
        width: var(--dot);
        height: var(--dot);
        border-radius: 50%;
        background: #7dffc0;
        box-shadow: 0 0 0 4px #7dffc02e;
        transition: box-shadow 0.2s;
      }
      .dot:hover::before,
      .held .dot::before {
        box-shadow: 0 0 0 9px #7dffc040;
      }
      .broken .dot::before {
        background: var(--alert);
        animation: alarm 1.5s infinite;
      }
      @keyframes alarm {
        from {
          box-shadow: 0 0 0 0 #ffb45c99;
        }
        to {
          box-shadow: 0 0 0 20px #ffb45c00;
        }
      }
      .card {
        position: absolute;
        bottom: 42px;
        left: 50%;
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 9px 15px;
        border: 1px solid var(--border);
        border-radius: 18px;
        background: var(--glass-dense);
        font-weight: 560;
        white-space: nowrap;
        visibility: hidden;
        transform: translateX(calc(-50% + var(--shift, 0px)));
      }
      .sensor:hover .card,
      .sensor:focus-within .card,
      .needs-care .card {
        visibility: visible;
      }
      .home .card,
      .held .card {
        display: none;
      }
      .broken .card {
        border-color: #ffb45c80;
      }
      .card button {
        height: 34px;
        padding: 0 14px;
        border-radius: 999px;
        background: var(--text);
        color: var(--text-dark);
        font-weight: 620;
      }
    `,
  ];

  @property({ attribute: false }) sensor!: Sensor;
  @query(".dot") private readonly dot!: HTMLElement;
  @query(".card") private readonly card!: HTMLElement | null;

  protected override updated() {
    const { card, sensor, rig } = this;
    if (!card) return;
    const { x } = rig.projection.project(sensor.x, sensor.y, sensor.z);
    const shift = shiftIntoWidth(x, card.offsetWidth / 2 + CARD_EDGE_GAP, rig.projection.width);
    card.style.setProperty("--shift", `${shift}px`);
  }

  override render() {
    const { sensor, studio, rig } = this;
    const { simulation, drag, isAtHome, view } = studio;
    const room = studio.home.roomOf(sensor);
    if (!room) return nothing;
    const { x, y } = rig.projection.project(sensor.x, sensor.y, sensor.z);
    const isShown = rig.hasLanded && (isAtHome || room === view.room);
    const isHeld = drag?.kind === "device" && drag.device === sensor;
    const state = sensor.atDoor ? simulation.doorSensorState : "ok";
    return html`
      <div
        class=${classMap({
          ...this.markClasses({ isShown, isHeld }),
          sensor: true,
          broken: state === "dead" || state === "waiting",
          "needs-care": state !== "ok" && isShown,
        })}
        style=${styleMap({ transform: translate(x, y) })}
        ${grabbable(deviceGestures(studio, rig.projection, sensor, { press: this.press, tap: this.tap }))}
        @pointerenter=${() => this.setHovered(true)}
        @pointerleave=${() => this.setHovered(false)}
      >
        <button
          class="dot"
          tabindex=${isShown ? 0 : -1}
          aria-label=${sensor.name}
          @keydown=${(event: KeyboardEvent) => handleDeviceKey(studio, sensor, event, this.tap)}
        ></button>
        <div class="card">
          <span>${state === "ok" ? this.stateText : REPAIR_TEXT[state]}</span>
          ${
            state === "dead"
              ? html`<button @click=${() => simulation.changeBattery()}>Batterie gewechselt</button>`
              : nothing
          }
        </div>
      </div>
    `;
  }

  private get stateText() {
    const { name, battery } = this.sensor;
    return battery === null ? name : `${name} ${Math.round(battery)} %`;
  }

  private readonly press = (event: PointerEvent) => {
    if ((event.target as Element).closest(".card button")) return false;
    this.dot.focus({ preventScroll: true });
    return true;
  };

  private readonly tap = () => {
    const { home, navigation, isAtHome } = this.studio;
    if (isAtHome) navigation.showRoom(home.roomOf(this.sensor)!);
  };

  private setHovered(isHovered: boolean) {
    const { view } = this.studio;
    if (isHovered) view.hoveredSensor = this.sensor;
    else if (view.hoveredSensor === this.sensor) view.hoveredSensor = null;
    this.studio.changed();
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-sensor-mark": SensorMark;
  }
}
