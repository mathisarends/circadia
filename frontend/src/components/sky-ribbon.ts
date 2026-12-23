import { css, html, type PropertyValues } from "lit";
import { customElement, property, query } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { live } from "lit/directives/live.js";
import { styleMap } from "lit/directives/style-map.js";
import { clockText, minutesIntoStrip, sun, timeInStrip } from "../core/clock";
import { translate } from "../core/dom";
import { paintSky } from "../day/sky-painter";
import type { StripScale } from "../day/strip-scale";
import { baseStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

@customElement("circadia-sky-ribbon")
export class SkyRibbon extends StudioElement {
  static override styles = [
    baseStyles,
    css`
      :host {
        position: relative;
        display: block;
        height: 26px;
      }
      canvas {
        display: block;
        width: 100%;
        height: 26px;
        border-radius: 13px;
      }
      input {
        position: absolute;
        inset: -9px 0;
        width: 100%;
        height: 44px;
        margin: 0;
        opacity: 0;
        cursor: pointer;
        touch-action: none;
      }
      input:focus-visible + .clock {
        outline: 2px solid var(--accent);
        outline-offset: 3px;
      }
      .clock {
        position: absolute;
        top: 50%;
        left: 0;
        display: grid;
        place-items: center;
        width: 48px;
        height: 48px;
        margin: -24px;
        border-radius: 50%;
        background: #ece9de;
        box-shadow:
          inset -7px -3px 0 0 #b9bccd,
          0 0 20px #cfd6ff80;
        color: #1b1d2b;
        font-size: 14px;
        font-weight: 700;
        letter-spacing: -0.02em;
        pointer-events: none;
        transition:
          background 0.4s,
          box-shadow 0.4s;
      }
      .clock.sun {
        background: #ffe39a;
        box-shadow:
          inset 0 0 0 0 #ffd36a,
          0 0 28px 6px #ffd36ab3;
      }
    `,
  ];

  @property({ attribute: false }) scale!: StripScale;
  @query("canvas") private readonly canvas!: HTMLCanvasElement;

  protected override updated(changed: PropertyValues<this>) {
    if (changed.has("scale") && this.scale.width) paintSky(this.canvas, this.scale);
  }

  override render() {
    const { shownTime, player } = this.studio;
    const isDay = shownTime > sun.rise && shownTime < sun.set;
    return html`
      <canvas aria-hidden="true"></canvas>
      <input
        type="range"
        min="0"
        max="1439"
        step="1"
        aria-label="Uhrzeit"
        aria-valuetext=${clockText(shownTime)}
        .value=${live(String(Math.floor(minutesIntoStrip(shownTime))))}
        @input=${(event: Event) =>
          player.showTime(timeInStrip((event.target as HTMLInputElement).valueAsNumber))}
      />
      <b
        class=${classMap({ clock: true, sun: isDay })}
        style=${styleMap({ transform: translate(this.scale.xOfTime(shownTime), 0) })}
        >${clockText(shownTime)}</b
      >
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-sky-ribbon": SkyRibbon;
  }
}
