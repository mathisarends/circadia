import { css, html, nothing } from "lit";
import { customElement, property } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { styleMap } from "lit/directives/style-map.js";
import { minutesIntoStrip } from "../core/clock";
import { lampColor } from "../core/colors";
import { Delay } from "../core/delay";
import { shiftIntoWidth, translate } from "../core/dom";
import type { StripScale } from "../day/strip-scale";
import { RingDrag } from "../gestures/light-drag";
import type { Light, Phase } from "../home/types";
import { fadeOf, lightText } from "../light/course";
import { lightStepFor } from "../studio/light-editor";
import "./circadia-light-ring";
import { RING_NEEDS, ringButtonStyles } from "./circadia-light-ring";
import { ICONS } from "./icons";
import { baseStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

const HOVER_OPENS_AFTER_MS = 140;
const HOVER_CLOSES_AFTER_MS = 180;
const EDGE_GAP = 12;

@customElement("circadia-phase-handles")
export class PhaseHandles extends StudioElement {
  static override styles = [
    baseStyles,
    ringButtonStyles,
    css`
      :host {
        display: contents;
      }
      .edge {
        position: absolute;
        top: 0;
        left: 0;
        width: 26px;
        margin-left: -13px;
        cursor: ew-resize;
        touch-action: none;
      }
      .edge::after {
        content: "";
        position: absolute;
        bottom: 8px;
        left: 50%;
        width: 6px;
        height: 24px;
        margin-left: -3px;
        border-radius: 3px;
        background: #ffffff9c;
        transition:
          background 0.15s,
          transform 0.15s;
      }
      .edge:hover::after,
      .edge.held::after {
        background: #fff;
        transform: scale(1.35, 1.15);
      }
      .fade-end {
        position: absolute;
        top: 0;
        left: 0;
        width: 26px;
        height: 26px;
        margin: -13px 0 0 -13px;
        cursor: ew-resize;
        touch-action: none;
      }
      .fade-end::after {
        content: "";
        position: absolute;
        inset: 8px;
        border: 2px solid #ffffffc4;
        border-radius: 50%;
        background: #171a27;
        transition: inset 0.15s;
      }
      .fade-end:hover::after,
      .fade-end.held::after {
        inset: 5px;
      }
      .point {
        position: absolute;
        top: 0;
        left: 0;
        width: 48px;
        height: 48px;
        margin: -24px 0 0 -24px;
        border-radius: 50%;
        cursor: ns-resize;
        touch-action: none;
      }
      .point.open {
        z-index: 7;
      }
      .point > i {
        position: absolute;
        inset: 11px;
        border-radius: 50%;
        background: radial-gradient(circle at 50% 45%, #fff, var(--light) 72%);
        box-shadow:
          0 0 0 3px #0d0f18,
          0 0 0 4.5px #ffffff9c,
          0 0 22px 2px var(--light);
        pointer-events: none;
        transition:
          inset 0.15s,
          box-shadow 0.15s;
      }
      .point:hover > i,
      .point.here > i {
        box-shadow:
          0 0 0 3px #0d0f18,
          0 0 0 5.5px #fff,
          0 0 26px 4px var(--light);
      }
      .point:hover > i {
        inset: 9px;
      }
      .point.inviting > i {
        animation: call 2.2s ease-in-out infinite;
      }
      @keyframes call {
        50% {
          inset: 7px;
        }
      }
      circadia-light-ring {
        z-index: 6;
      }
      .ring-button {
        top: calc(50% - 76px);
      }
      @media (max-width: 620px) {
        .edge::after {
          display: none;
        }
      }
    `,
  ];

  @property({ attribute: false }) phase!: Phase;
  @property({ attribute: false }) scale!: StripScale;
  @property({ attribute: false }) x = 0;
  private readonly hover = new Delay();

  override render() {
    const { studio, phase } = this;
    if (studio.home.phaseIndexOf(phase.id) < 0) return nothing;
    const light = studio.lights.ofPhase(phase.id);
    return html`${this.renderTiming()}${this.renderPoint(light)}${this.renderRing(light)}`;
  }

  private renderTiming() {
    const { phase, scale, studio } = this;
    const { home, lights, drag } = studio;
    const yAt = (time: number) => scale.yOfBrightness(lights.shownCourse(time).brightness);
    const isHeld = drag?.kind === "timing" && drag.phaseId === phase.id;
    const top = yAt(phase.start) + EDGE_GAP;
    const end = phase.start + fadeOf(home.phases, home.phaseIndexOf(phase.id));
    const endsNextDay = minutesIntoStrip(end) < minutesIntoStrip(phase.start);
    return html`
      <div
        class=${classMap({ edge: true, held: isHeld })}
        data-part="edge"
        data-phase=${phase.id}
        style=${styleMap({
          transform: translate(scale.xOfTime(phase.start), top),
          height: `${scale.height - top}px`,
        })}
      ></div>
      <div
        class=${classMap({ "fade-end": true, held: isHeld && drag.changesFade })}
        data-part="fade-end"
        data-phase=${phase.id}
        ?hidden=${scale.isNarrow || endsNextDay}
        style=${styleMap({ transform: translate(scale.xOfTime(end), yAt(end)) })}
      ></div>
    `;
  }

  private renderPoint(light: Light) {
    const { phase, scale, studio } = this;
    const isHere = phase.id === studio.shownPhase.id;
    return html`
      <div
        class=${classMap({
          point: true,
          here: isHere,
          open: studio.isPhaseRingOpen(phase),
          inviting: isHere && !studio.hints.lightWasChanged,
        })}
        data-part="point"
        data-phase=${phase.id}
        tabindex="0"
        role="slider"
        aria-label="Licht: ${phase.name}"
        aria-valuemin="1"
        aria-valuemax="100"
        aria-valuenow=${Math.round(light.brightness)}
        aria-valuetext=${lightText(light)}
        style=${styleMap({
          transform: translate(this.x, scale.yOfBrightness(light.brightness)),
          "--light": lampColor(light.warmth),
        })}
        @keydown=${this.handleKey}
        @pointerenter=${this.openByHover}
        @pointerleave=${this.closeAfterHover}
      >
        <i></i>
      </div>
    `;
  }

  private renderRing(light: Light) {
    const { phase, scale, studio, x } = this;
    const { view, home, drag, focusedLamp, isAtHome } = studio;
    const isOpen = studio.isPhaseRingOpen(phase);
    const { brightness } = isOpen && drag instanceof RingDrag ? drag.was : light;
    const canBeRemoved = isOpen && !drag && view.phaseId === phase.id && home.phases.length > 1;
    return html`
      <circadia-light-ring
        .target=${{ lamp: focusedLamp, phaseId: phase.id, isOnStrip: true }}
        .light=${light}
        .caption=${focusedLamp?.name ?? (isAtHome ? "Alle Räume" : "Alle Lampen")}
        .open=${isOpen}
        style=${styleMap({
          transform: translate(x, scale.yOfBrightness(brightness)),
          "--shift": `${shiftIntoWidth(x, RING_NEEDS, scale.width)}px`,
        })}
        @pointerenter=${this.stayOpen}
        @pointerleave=${this.closeAfterHover}
      >
        ${
          canBeRemoved
            ? html`<button
                class="ring-button"
                aria-label="Abschnitt entfernen"
                title="Entfernen"
                @click=${() => studio.phaseEditor.remove(phase.id)}
              >
                ${ICONS.bin}
              </button>`
            : nothing
        }
      </circadia-light-ring>
    `;
  }

  private handleKey(event: KeyboardEvent) {
    const { studio, phase } = this;
    const step = lightStepFor(event.key);
    if (event.key === "Enter") studio.phaseEditor.toggle(phase.id);
    else if (event.key === "Delete") studio.phaseEditor.remove(phase.id);
    else if (step) studio.lightEditor.stepBy(studio.focusedLamp, studio.home.phaseIndexOf(phase.id), step);
    else return;
    event.preventDefault();
  }

  private openByHover(event: PointerEvent) {
    if (event.pointerType !== "mouse" || this.studio.drag) return;
    this.hover.start(HOVER_OPENS_AFTER_MS, () => this.showRingOf(this.phase.id));
  }

  private stayOpen(event: PointerEvent) {
    if (event.pointerType === "mouse" && !this.studio.drag) this.hover.cancel();
  }

  private closeAfterHover() {
    this.hover.start(HOVER_CLOSES_AFTER_MS, () => {
      if (this.studio.view.hoveredPhaseId === this.phase.id) this.showRingOf(null);
    });
  }

  private showRingOf(phaseId: string | null) {
    this.studio.view.hoveredPhaseId = phaseId;
    this.studio.changed();
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-phase-handles": PhaseHandles;
  }
}
