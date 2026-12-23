import { css, html, nothing } from "lit";
import { customElement, property, query } from "lit/decorators.js";
import { clockText, type SunEvent } from "../core/clock";
import { translate } from "../core/dom";
import { clamp } from "../core/numbers";
import type { StripScale } from "../day/strip-scale";
import type { TimingDrag } from "../gestures/strip-drags";
import { baseStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

const VISIT_REACH = 7;
const SUN_TEXT: Record<SunEvent, string> = { rise: "Sonnenaufgang", set: "Sonnenuntergang" };

interface BubbleText {
  title: string;
  detail: string;
  time: number;
}

@customElement("circadia-strip-bubble")
export class StripBubble extends StudioElement {
  static override styles = [
    baseStyles,
    css`
      :host {
        display: contents;
      }
      div {
        position: absolute;
        bottom: calc(100% + 8px);
        left: 0;
        z-index: 6;
        display: grid;
        justify-items: center;
        pointer-events: none;
        text-shadow:
          0 1px 12px #000,
          0 0 4px #000;
        white-space: nowrap;
      }
      b {
        font-size: 25px;
        line-height: 1.1;
      }
      small {
        color: #ffffffe0;
        font-size: 14px;
        font-weight: 560;
      }
    `,
  ];

  @property({ attribute: false }) scale!: StripScale;
  @query("div") private readonly bubble!: HTMLElement | null;
  private text: BubbleText | null = null;

  protected override willUpdate() {
    const { drag } = this.studio;
    this.text = drag?.kind === "timing" ? this.timingText(drag) : this.lateVisitText();
  }

  protected override updated() {
    const { bubble, text, scale } = this;
    if (!bubble || !text) return;
    const half = bubble.offsetWidth / 2;
    bubble.style.transform = translate(clamp(scale.xOfTime(text.time), half, scale.width - half) - half, 0);
  }

  override render() {
    const { text } = this;
    if (!text) return nothing;
    return html`<div>
      <b>${text.title}</b>${text.detail ? html`<small>${text.detail}</small>` : nothing}
    </div>`;
  }

  private timingText({ phaseId, pushedAway, wantedStart, changesFade }: TimingDrag): BubbleText {
    if (pushedAway) return { title: pushedAway.name, detail: "fällt weg", time: wantedStart };
    const { home } = this.studio;
    const { start, fade, sun } = home.phases[home.phaseIndexOf(phaseId)];
    if (changesFade) return { title: fade ? `${fade} min` : "Sofort", detail: "Übergang", time: start };
    return { title: clockText(start), detail: sun ? SUN_TEXT[sun] : "", time: start };
  }

  private lateVisitText(): BubbleText | null {
    const { drag, player, isAtHome, simulation, view, shownTime } = this.studio;
    if (drag || player.isPlaying || player.previewTime === null || isAtHome) return null;
    const shownX = this.scale.xOfTime(shownTime);
    const visit = simulation
      .lateVisitsIn(view.room)
      .find(({ time }) => Math.abs(this.scale.xOfTime(time) - shownX) < VISIT_REACH);
    return visit ? { title: simulation.lateText(visit), detail: "", time: shownTime } : null;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-strip-bubble": StripBubble;
  }
}
