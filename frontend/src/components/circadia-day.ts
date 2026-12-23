import { css, html } from "lit";
import { customElement, query, state } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";
import { blurFocusedElement } from "../core/dom";
import { phaseMiddles } from "../day/strip-layout";
import { StripScale } from "../day/strip-scale";
import type { ScreenPoint } from "../gestures/drag";
import { grabbable, type GrabOptions } from "../gestures/grabbable";
import { PointDrag } from "../gestures/light-drag";
import { ScrubDrag, TimingDrag } from "../gestures/strip-drags";
import { phaseIndexAt } from "../light/course";
import "./circadia-course";
import "./circadia-phase-handles";
import "./circadia-phase-names";
import "./circadia-playback";
import "./circadia-sky-ribbon";
import "./circadia-strip-bubble";
import "./circadia-time-row";
import { baseStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

const DRAG_STARTS_AFTER = 4;

type PartKind = "course" | "edge" | "fade-end" | "time" | "point";

interface PressedPart {
  kind: PartKind;
  phaseId: string;
}

const partIn = (event: Event) =>
  event.composedPath().find((target) => target instanceof HTMLElement && target.dataset.part) as
    HTMLElement | undefined;

function heightForWindow() {
  if (innerHeight < 760) return 122;
  return innerWidth < 620 ? 136 : 156;
}

@customElement("circadia-day")
export class Day extends StudioElement {
  static override styles = [
    baseStyles,
    css`
      :host {
        position: absolute;
        inset: auto 0 0;
        display: block;
        max-width: 1500px;
        margin: 0 auto;
        padding: 0 24px 16px;
      }
      .track {
        position: relative;
        touch-action: none;
      }
      @media (max-width: 620px) {
        :host {
          padding: 0 14px 10px;
        }
      }
    `,
  ];

  @state() private scale = new StripScale(0, heightForWindow());
  @query(".track") private readonly track!: HTMLElement;
  private pressed!: PressedPart;
  private readonly gestures: GrabOptions = {
    startsAfter: DRAG_STARTS_AFTER,
    press: (event) => this.press(event),
    begin: (start, now) => this.studio.begin(this.dragFrom(start, now)),
    tap: (event) => this.tap(event.clientX),
  };

  override connectedCallback() {
    super.connectedCallback();
    addEventListener("resize", this.fit);
  }

  override disconnectedCallback() {
    super.disconnectedCallback();
    removeEventListener("resize", this.fit);
  }

  protected override firstUpdated() {
    new ResizeObserver(this.fit).observe(this.track);
  }

  override render() {
    const { scale, studio } = this;
    const { phases } = studio.home;
    const middles = phaseMiddles(phases, scale);
    return html`
      <div class="track" ${grabbable(this.gestures)}>
        <circadia-playback .scale=${scale} .middles=${middles}></circadia-playback>
        <circadia-course .scale=${scale}></circadia-course>
        ${repeat(
          phases,
          ({ id }) => id,
          (phase, index) =>
            html`<circadia-phase-handles
              .phase=${phase}
              .scale=${scale}
              .x=${middles[index]}
            ></circadia-phase-handles>`,
        )}
        <circadia-phase-names .scale=${scale} .middles=${middles}></circadia-phase-names>
        <circadia-sky-ribbon .scale=${scale}></circadia-sky-ribbon>
        <circadia-time-row .scale=${scale}></circadia-time-row>
        <circadia-strip-bubble .scale=${scale}></circadia-strip-bubble>
      </div>
    `;
  }

  private readonly fit = () => {
    this.scale = new StripScale(this.track.clientWidth, heightForWindow());
  };

  private stripX(clientX: number) {
    return clientX - this.track.getBoundingClientRect().left;
  }

  private press(event: PointerEvent) {
    const part = partIn(event);
    if (!part) return false;
    const { phases } = this.studio.home;
    const phaseBelow = phases[phaseIndexAt(phases, this.scale.timeAtX(this.stripX(event.clientX)))];
    this.pressed = { kind: part.dataset.part as PartKind, phaseId: part.dataset.phase ?? phaseBelow.id };
    this.studio.player.stop();
    blurFocusedElement();
    if (part.tabIndex === 0) part.focus({ preventScroll: true });
    return true;
  }

  private dragFrom(start: ScreenPoint, now: ScreenPoint) {
    const { studio, scale } = this;
    const { kind, phaseId } = this.pressed;
    const isSideways = Math.abs(now.x - start.x) > Math.abs(now.y - start.y);
    if (kind === "fade-end") return new TimingDrag(studio, phaseId, "fade", scale, start);
    if (kind === "edge" || kind === "time")
      return new TimingDrag(studio, phaseId, isSideways ? "start" : "fade-upwards", scale, start);
    if (kind === "course" && isSideways)
      return new ScrubDrag(studio, ({ x }) => scale.timeAtX(this.stripX(x)));
    const target = { lamp: studio.focusedLamp, phaseId, isOnStrip: true };
    return new PointDrag(studio, target, start, scale.curveHeight);
  }

  private tap(clientX: number) {
    const { player, phaseEditor, home, view } = this.studio;
    const { kind, phaseId } = this.pressed;
    if (kind === "point") phaseEditor.toggle(phaseId);
    else if (kind === "course") {
      view.phaseId = null;
      player.showTime(this.scale.timeAtX(this.stripX(clientX)));
    } else player.showTime(home.phases[home.phaseIndexOf(phaseId)].start);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-day": Day;
  }
}
