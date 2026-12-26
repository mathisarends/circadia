import { css, html, svg } from "lit";
import { customElement, property } from "lit/decorators.js";
import { styleMap } from "lit/directives/style-map.js";
import { lampColor } from "../core/colors";
import { clamp } from "../core/numbers";
import { screenPointOf, type ScreenPoint } from "../gestures/drag";
import { RingDrag, type LightAxis, type LightTarget } from "../gestures/light-drag";
import type { Light } from "../home/types";
import { warmthWord } from "../light/course";
import { baseStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

export const RING_NEEDS = 90;
const RADIUS = 62;
const HALF_HEIGHT = 54;
const BOX = 156;
const INNER_EDGE = 38;

type Side = -1 | 1;

const SUN_GLYPH = svg`
  <circle r="2.8" />
  <path d="M0-7v1.6M0 5.4V7M-7 0h1.6M5.4 0H7M-5-5l1.2 1.2M3.8 3.8 5 5M-5 5l1.2-1.2M3.8-3.8 5-5" />`;
const FLAME_GLYPH = svg`
  <path d="M.3-7C1-4.2 4.2-3 4.2.8a4.2 4.2 0 0 1-8.4 0c0-1.8.9-2.8 1.7-3.6.3 1 .8 1.4 1.3 1.4C-1.6-3.6-.9-5.6.3-7Z" />`;

const AXES: { axis: LightAxis; side: Side; glyph: typeof SUN_GLYPH }[] = [
  { axis: "brightness", side: -1, glyph: SUN_GLYPH },
  { axis: "warmth", side: 1, glyph: FLAME_GLYPH },
];

function pointOnRing(side: Side, value: number) {
  const y = HALF_HEIGHT - (2 * HALF_HEIGHT * value) / 100;
  const x = side * Math.sqrt(RADIUS ** 2 - y ** 2);
  return `${x.toFixed(1)} ${y.toFixed(1)}`;
}

const arc = (side: Side, value: number) =>
  `M${pointOnRing(side, 0)}A${RADIUS} ${RADIUS} 0 0 ${side < 0 ? 1 : 0} ${pointOnRing(side, value)}`;

const RAILS = svg`
  <path class="back" d=${arc(-1, 100)} />
  <path class="back" d=${arc(1, 100)} />
  <path class="rail" d=${arc(-1, 100)} />`;

export const ringButtonStyles = css`
  .ring-button {
    --icon-size: 17px;
    position: absolute;
    top: calc(50% + 46px);
    left: calc(50% - 16px);
    display: grid;
    place-items: center;
    width: 32px;
    height: 32px;
    border: 1px solid var(--border);
    border-radius: 50%;
    background: var(--glass-dense);
  }
  .ring-button:hover {
    background: var(--glass-hover);
  }
`;

@customElement("circadia-light-ring")
export class LightRing extends StudioElement {
  static override styles = [
    baseStyles,
    css`
      :host {
        position: absolute;
        top: 0;
        left: 0;
        width: 156px;
        height: 156px;
        margin: -78px 0 0 -78px;
        border-radius: 50%;
        cursor: grab;
        pointer-events: none;
        touch-action: none;
      }
      :host([scene]) .warmth,
      :host([scene]) .of-warmth {
        display: none;
      }
      :host([open]) {
        pointer-events: auto;
      }
      :host([held]) {
        cursor: grabbing;
      }
      :host([compact]) {
        width: 122px;
        height: 122px;
        margin: -61px 0 0 -61px;
      }
      .ring {
        position: absolute;
        top: 50%;
        left: 50%;
        width: 160px;
        height: 160px;
        margin: -80px;
        fill: none;
        stroke-linecap: round;
        opacity: 0;
        pointer-events: none;
        transform: scale(0.6);
        transition:
          opacity 0.14s,
          transform 0.24s cubic-bezier(0.2, 1.5, 0.4, 1);
      }
      :host([compact]) .ring {
        width: 126px;
        height: 126px;
        margin: -63px;
      }
      :host([open]) .ring {
        opacity: 1;
        transform: none;
      }
      .back {
        stroke: #0a0c14d9;
        stroke-width: 22;
      }
      .rail {
        stroke: #ffffff33;
        stroke-width: 9;
      }
      .fill {
        stroke: var(--light);
        stroke-width: 9;
        filter: drop-shadow(0 0 5px var(--light));
      }
      .warmth {
        stroke-width: 9;
      }
      .was {
        fill: #fff;
        stroke: #0a0c14;
        stroke-width: 1.5;
      }
      .knob {
        stroke: #1b1d2b;
        stroke-width: 1.7;
      }
      .knob > .plate {
        fill: #fff;
        stroke: #0a0c14;
        stroke-width: 2;
        transition: r 0.15s;
      }
      .knob.of-warmth > path {
        fill: var(--light);
      }
      :host([axis="brightness"]) .of-brightness > .plate,
      :host([axis="warmth"]) .of-warmth > .plate {
        r: 16px;
      }
      :host([open][inviting]) .plate {
        animation: lure 1.4s ease-in-out infinite;
      }
      @keyframes lure {
        50% {
          r: 16px;
        }
      }
      .text {
        position: absolute;
        bottom: calc(50% + 74px);
        left: 50%;
        display: grid;
        grid-template-columns: 84px 84px;
        justify-items: center;
        opacity: 0;
        pointer-events: none;
        text-shadow:
          0 1px 12px #000,
          0 0 4px #000;
        transform: translateX(calc(-50% + var(--shift, 0px)));
        transition: opacity 0.14s;
        white-space: nowrap;
      }
      :host([compact]) .text {
        bottom: calc(50% + 58px);
      }
      :host([low]) .text {
        top: calc(50% + 74px);
        bottom: auto;
      }
      :host([open]) .text {
        opacity: 1;
      }
      small {
        grid-column: 1 / -1;
        color: #ffffffe0;
        font-size: 14px;
        font-weight: 560;
      }
      b {
        width: 84px;
        font-size: 19px;
        line-height: 1.2;
        text-align: center;
        transition: opacity 0.15s;
      }
      :host([held][axis="brightness"]) b.of-warmth,
      :host([held][axis="warmth"]) b.of-brightness {
        opacity: 0.35;
      }
    `,
  ];

  @property({ attribute: false }) target!: LightTarget;
  @property({ attribute: false }) light!: Light;
  @property({ attribute: false }) caption = "";
  @property({ type: Boolean, reflect: true }) open = false;
  @property({ type: Boolean, reflect: true }) low = false;

  constructor() {
    super();
    this.addEventListener("pointerdown", this.press);
    this.addEventListener("pointermove", (event) => this.pull?.move(screenPointOf(event)));
    this.addEventListener("pointerup", () => this.pull?.end(false));
    this.addEventListener("pointercancel", () => this.pull?.end(true));
  }

  private get pull() {
    const { drag } = this.studio;
    const { lamp, phaseId, isOnStrip } = this.target;
    const isMine =
      drag?.kind === "light" &&
      drag.isOnStrip === isOnStrip &&
      drag.lamp === lamp &&
      (!isOnStrip || drag.phaseId === phaseId);
    return isMine ? drag : null;
  }

  private get sceneControls() {
    const { studio, target } = this;
    return !studio.isAtHome && !target.lamp && !!studio.view.room.draft[target.phaseId]?.hueBase;
  }

  protected override updated() {
    const { pull, studio, target } = this;
    this.toggleAttribute("scene", this.sceneControls);
    this.setAttribute("axis", pull?.axis ?? "");
    this.toggleAttribute("held", Boolean(pull?.hasChanged));
    this.toggleAttribute("inviting", !studio.hints.lightWasChanged);
    this.toggleAttribute("compact", !target.isOnStrip && studio.isAtHome);
  }

  override render() {
    const { light, pull } = this;
    return html`
      <svg
        class="ring"
        viewBox="-80 -80 160 160"
        aria-hidden="true"
        style=${styleMap({ "--light": lampColor(light.warmth) })}
      >
        <linearGradient id="warmth" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="54" y2="-54">
          <stop offset="0" stop-color="#dae7ff" />
          <stop offset=".2" stop-color="#fff6e9" />
          <stop offset=".45" stop-color="#ffe2b6" />
          <stop offset=".63" stop-color="#ffcd8a" />
          <stop offset=".87" stop-color="#ffaa54" />
          <stop offset="1" stop-color="#ff923a" />
        </linearGradient>
        ${RAILS}
        <path class="fill" d=${arc(-1, light.brightness)} />
        <path class="warmth" stroke="url(#warmth)" d=${arc(1, 100)} />
        ${AXES.filter(({ axis }) => pull?.axis === axis).map(
          ({ axis, side }) =>
            svg`<circle class="was" r="2.8" transform="translate(${pointOnRing(side, pull!.was[axis])})" />`,
        )}
        ${AXES.map(
          ({ axis, side, glyph }) => svg`
            <g class="knob of-${axis}" transform="translate(${pointOnRing(side, light[axis])})">
              <circle class="plate" r="13" />${glyph}
            </g>`,
        )}
      </svg>
      <div class="text">
        <small>${this.caption}</small>
        <b class="of-brightness">${Math.round(light.brightness)} %</b>
        <b class="of-warmth">${warmthWord(light.warmth)}</b>
      </div>
      <slot></slot>
    `;
  }

  private read(point: ScreenPoint) {
    const box = this.getBoundingClientRect();
    const scale = box.width / BOX;
    const x = (point.x - box.left - box.width / 2) / scale;
    const y = (point.y - box.top - box.height / 2) / scale;
    const axis: LightAxis = x < 0 ? "brightness" : "warmth";
    return { axis, fromCenter: Math.hypot(x, y), value: clamp(50 - (y / HALF_HEIGHT) * 50, -20, 120) };
  }

  private press(event: PointerEvent) {
    if ((event.target as Element).closest("button")) return;
    event.preventDefault();
    event.stopPropagation();
    const start = screenPointOf(event);
    const { axis, fromCenter } = this.read(start);
    if (this.sceneControls && axis === "warmth") return;
    if (event.button || fromCenter < INNER_EDGE || this.studio.drag) return;
    this.setPointerCapture(event.pointerId);
    const valueAt = (point: ScreenPoint) => this.read(point).value;
    this.studio.begin(new RingDrag(this.studio, this.target, axis, valueAt, start)).move(start);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-light-ring": LightRing;
  }
}
