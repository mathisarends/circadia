import { css, html, nothing, type TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { repeat } from "lit/directives/repeat.js";
import { styleMap } from "lit/directives/style-map.js";
import { clockText } from "../core/clock";
import { translate } from "../core/dom";
import { spreadOut } from "../day/strip-layout";
import type { StripScale } from "../day/strip-scale";
import type { Phase } from "../home/types";
import { ICONS } from "./icons";
import { baseStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

const TAG_WIDTH = 50;
const SUN_TAG_WIDTH = 68;
const SPLIT_BUTTON_WIDTH = 38;
const START_STEPS: Record<string, number> = { ArrowLeft: -5, ArrowRight: 5 };
const FADE_STEPS: Record<string, number> = { ArrowUp: 5, ArrowDown: -5 };

interface Tag {
  id: string;
  x: number;
  width: number;
  render(x: number): TemplateResult;
}

@customElement("circadia-time-row")
export class TimeRow extends StudioElement {
  static override styles = [
    baseStyles,
    css`
      :host {
        position: relative;
        display: block;
        height: 34px;
        margin-top: 9px;
      }
      .time {
        --icon-size: 14px;
        position: absolute;
        top: 0;
        left: 0;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 4px;
        min-width: 44px;
        height: 34px;
        padding: 0 4px;
        border-radius: 999px;
        background: #ffffff12;
        color: #ffffffd0;
        font-weight: 620;
        cursor: ew-resize;
        touch-action: none;
        translate: -50% 0;
      }
      .time::before {
        content: "";
        position: absolute;
        bottom: calc(100% - 5px);
        left: calc(50% + var(--tick, 0px));
        width: 2px;
        height: 9px;
        margin-left: -1px;
        border-radius: 1px;
        background: #ffffff8c;
      }
      .time:hover,
      .time.held {
        background: #ffffff30;
        color: #fff;
      }
      .time > * {
        pointer-events: none;
      }
      .time .icon {
        fill: #ffd36a;
        stroke: #ffd36a;
      }
      .split {
        --icon-size: 16px;
        --icon-stroke: 2.4;
        position: absolute;
        top: 1px;
        left: 0;
        display: grid;
        place-items: center;
        width: 32px;
        height: 32px;
        border: 1.5px dashed #ffffff85;
        border-radius: 50%;
        color: #fff;
        translate: -50% 0;
      }
      .split::before {
        content: "";
        position: absolute;
        inset: -5px;
      }
      .split:hover {
        border-style: solid;
        background: var(--text);
        color: var(--text-dark);
      }
      @media (max-width: 620px) {
        .time {
          min-width: 36px;
          padding: 0;
          font-size: 13.5px;
        }
      }
    `,
  ];

  @property({ attribute: false }) scale!: StripScale;

  override render() {
    const tags = this.tags.sort((a, b) => a.x - b.x);
    const positions = spreadOut(
      tags.map(({ x }) => x),
      tags.map(({ width }) => width),
      this.scale.width,
    );
    return repeat(
      tags,
      ({ id }) => id,
      (tag, index) => tag.render(positions[index]),
    );
  }

  private get tags(): Tag[] {
    const { studio, scale } = this;
    const tags = studio.home.phases.map((phase) => ({
      id: phase.id,
      x: scale.xOfTime(phase.start),
      width: phase.sun ? SUN_TAG_WIDTH : TAG_WIDTH,
      render: (x: number) => this.renderTime(phase, x),
    }));
    const splitTime =
      studio.drag || studio.player.isPlaying ? null : studio.phaseEditor.splitTimeNear(studio.shownTime);
    if (splitTime === null) return tags;
    const splitTag = {
      id: "split",
      x: scale.xOfTime(studio.shownTime),
      width: SPLIT_BUTTON_WIDTH,
      render: (x: number) => this.renderSplitButton(splitTime, x),
    };
    return [...tags, splitTag];
  }

  private renderTime(phase: Phase, x: number) {
    const { drag } = this.studio;
    const tick = this.scale.xOfTime(phase.start) - x;
    return html`
      <div
        class=${classMap({ time: true, held: drag?.kind === "timing" && drag.phaseId === phase.id })}
        data-part="time"
        data-phase=${phase.id}
        tabindex="0"
        role="slider"
        aria-label="${phase.name} beginnt"
        aria-valuetext="${clockText(phase.start)}, Übergang ${phase.fade} Minuten"
        style=${styleMap({ transform: translate(x, 0), "--tick": `${tick.toFixed(1)}px` })}
        @keydown=${(event: KeyboardEvent) => this.handleKey(event, phase.id)}
      >
        ${phase.sun ? ICONS.sun : nothing}<span>${clockText(phase.start)}</span>
      </div>
    `;
  }

  private renderSplitButton(splitTime: number, x: number) {
    const text = `Neuer Abschnitt ab ${clockText(splitTime)}`;
    return html`
      <button
        class="split"
        title=${text}
        aria-label=${text}
        style=${styleMap({ transform: translate(x, 0) })}
        @click=${() => this.studio.phaseEditor.split()}
      >
        ${ICONS.plus}
      </button>
    `;
  }

  private handleKey(event: KeyboardEvent, phaseId: string) {
    const { phaseEditor } = this.studio;
    const startStep = START_STEPS[event.key];
    const fadeStep = FADE_STEPS[event.key];
    if (startStep) phaseEditor.stepStart(phaseId, startStep);
    else if (fadeStep) phaseEditor.stepFade(phaseId, fadeStep);
    else return;
    event.preventDefault();
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-time-row": TimeRow;
  }
}
