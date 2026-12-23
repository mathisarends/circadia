import { css, html } from "lit";
import { customElement, property } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { styleMap } from "lit/directives/style-map.js";
import { translate } from "../core/dom";
import { STRIP_SIDE, type StripScale } from "../day/strip-scale";
import { ICONS } from "./icons";
import { baseStyles, buttonStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

const POINT_RADIUS = 24;
const POINT_CREST = 14;
const RING_RADIUS = 96;
const COURSE_STEP = 6;
const GAP_ABOVE_COURSE = 12;

@customElement("circadia-playback")
export class Playback extends StudioElement {
  static override styles = [
    baseStyles,
    buttonStyles,
    css`
      :host {
        position: absolute;
        bottom: 100%;
        left: 0;
        z-index: 3;
      }
      div {
        display: flex;
        gap: 10px;
        transition:
          opacity 0.15s,
          transform 0.25s;
      }
      .faded {
        opacity: 0;
      }
      .crowded {
        opacity: 0;
        pointer-events: none;
      }
      @media (max-width: 620px) {
        div {
          gap: 8px;
        }
        .ringed {
          opacity: 0;
          pointer-events: none;
        }
      }
    `,
  ];

  @property({ attribute: false }) scale!: StripScale;
  @property({ attribute: false }) middles: number[] = [];

  override render() {
    const { player, home } = this.studio;
    const openRings = this.middles.filter((_, index) => this.studio.isPhaseRingOpen(home.phases[index]));
    const classes = {
      faded: this.isPulling,
      crowded: openRings.some((x) => x - RING_RADIUS < this.endsAt),
      ringed: openRings.length > 0,
    };
    return html`
      <div class=${classMap(classes)} style=${styleMap({ transform: translate(0, this.highestPoint) })}>
        <button
          class="round"
          aria-label=${player.isPlaying ? "Anhalten" : "Den Tag abspielen"}
          @click=${() => player.toggle()}
        >
          ${player.isPlaying ? ICONS.pause : ICONS.play}
        </button>
        <button class="pill" ?hidden=${player.previewTime === null} @click=${() => player.returnToNow()}>
          Jetzt
        </button>
      </div>
    `;
  }

  private get endsAt() {
    return this.scale.isNarrow ? 118 : 128;
  }

  private get isPulling() {
    const { drag } = this.studio;
    if (drag?.kind === "light") return drag.isOnStrip && drag.hasChanged;
    return drag?.kind === "timing" || drag?.kind === "scrub";
  }

  private get highestPoint() {
    const { scale, middles, endsAt, studio } = this;
    const { lights, home } = studio;
    const points = middles
      .map((x, index) => ({ x, light: lights.ofPhase(home.phases[index].id) }))
      .filter(({ x }) => x - POINT_RADIUS < endsAt)
      .map(({ light }) => scale.yOfBrightness(light.brightness) - POINT_CREST);
    const curves = lights.allCourses.flatMap((lightAt) => {
      const heights = [];
      for (let x = STRIP_SIDE; x <= endsAt + COURSE_STEP; x += COURSE_STEP)
        heights.push(scale.yOfBrightness(lightAt(scale.timeAtX(x)).brightness));
      return heights;
    });
    return Math.min(scale.height, ...points, ...curves) - GAP_ABOVE_COURSE;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-playback": Playback;
  }
}
