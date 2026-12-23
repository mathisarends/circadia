import { provide } from "@lit/context";
import { css, html, LitElement } from "lit";
import { customElement, query } from "lit/decorators.js";
import { styleMap } from "lit/directives/style-map.js";
import { timeInSkyPicture, wrapMinutes } from "../core/clock";
import { colorAt, mixColors, rgba, SKY_LOW_COLORS, SKY_TOP_COLORS, type Rgb } from "../core/colors";
import { screenPointOf } from "../gestures/drag";
import { Shortcuts } from "../gestures/shortcuts";
import { WheelZoom } from "../gestures/wheel-zoom";
import { CameraRig } from "../scene/camera-rig";
import type { Studio } from "../studio/studio";
import "./day";
import type { Day } from "./day";
import "./header";
import type { Header } from "./header";
import "./marks";
import "./notice";
import "./scene";
import type { SceneElement } from "./scene";
import "./tray";
import { rigContext, studioContext } from "./context";

const NIGHT_INNER: Rgb = [32, 37, 58];
const NIGHT_OUTER: Rgb = [11, 13, 21];
const LONGEST_FRAME_SECONDS = 0.05;

@customElement("circadia-app")
export class App extends LitElement {
  static override styles = css`
    :host {
      --text: #fbf7ee;
      --text-soft: #ffffffa8;
      --text-dark: #14161f;
      --glass: #12141fb8;
      --glass-dense: #12141fe8;
      --glass-hover: #2a2e42;
      --border: #ffffff26;
      --accent: #ffcf8f;
      --alert: #ffb45c;
      position: fixed;
      inset: 0;
      display: block;
      overflow: hidden;
      color: var(--text);
      font-family: ui-sans-serif, system-ui, sans-serif;
      font-size: 15px;
      font-variant-numeric: tabular-nums;
      line-height: 1.35;
      user-select: none;
      -webkit-user-select: none;
      -webkit-tap-highlight-color: transparent;
    }
    main {
      position: absolute;
      inset: 0;
      background: radial-gradient(110% 85% at 50% 42%, var(--sky-inner), var(--sky-outer));
    }
    .shade {
      position: absolute;
      inset: auto 0 0;
      height: 290px;
      background: linear-gradient(0deg, #080a12e8 14%, #080a12a6 52%, transparent);
      pointer-events: none;
    }
  `;

  @provide({ context: studioContext }) readonly studio: Studio;
  @provide({ context: rigContext }) readonly rig: CameraRig;
  @query("circadia-scene") private readonly scene!: SceneElement;
  @query("circadia-header") private readonly header!: Header;
  @query("circadia-day") private readonly day!: Day;
  private readonly shortcuts: Shortcuts;
  private readonly wheelZoom: WheelZoom;
  private drawnAt = performance.now();

  constructor(studio: Studio) {
    super();
    this.studio = studio;
    this.rig = new CameraRig(studio);
    this.shortcuts = new Shortcuts(studio, this.rig);
    this.wheelZoom = new WheelZoom(studio, this.rig);
    this.studio.subscribe(() => this.requestUpdate());
    this.addEventListener("wheel", (event) => this.wheelZoom.roll(event), { passive: false });
    this.addEventListener("pointermove", this.followMouse);
    this.addEventListener("pointerleave", () => (this.shortcuts.mousePoint = null));
    addEventListener("keydown", (event) => this.shortcuts.handle(event));
  }

  protected override firstUpdated() {
    const observer = new ResizeObserver(this.fit);
    observer.observe(this);
    observer.observe(this.day);
    requestAnimationFrame(this.drawFrame);
  }

  override render() {
    const time = timeInSkyPicture(wrapMinutes(this.studio.shownTime));
    const sky = {
      "--sky-inner": rgba(mixColors(NIGHT_INNER, colorAt(SKY_LOW_COLORS, time), 0.34)),
      "--sky-outer": rgba(mixColors(NIGHT_OUTER, colorAt(SKY_TOP_COLORS, time), 0.26)),
    };
    return html`
      <main style=${styleMap(sky)}>
        <circadia-scene></circadia-scene>
        <div class="shade"></div>
        <circadia-marks .measureObstacle=${this.measureObstacle}></circadia-marks>
        <circadia-header></circadia-header>
        <circadia-notice></circadia-notice>
        <circadia-tray aria-label="Neue Geräte, Türen und Räume"></circadia-tray>
        <circadia-day aria-label="Der Lichtverlauf"></circadia-day>
      </main>
    `;
  }

  private readonly measureObstacle = () => this.header.measureChanges();

  private readonly fit = () => {
    const dayHeight = this.day.offsetHeight;
    this.style.setProperty("--day-height", `${dayHeight}px`);
    this.rig.resize(this.clientWidth, this.clientHeight, dayHeight);
    this.scene.resize();
    this.studio.changed();
  };

  private readonly drawFrame = () => {
    const now = performance.now();
    const seconds = Math.min(LONGEST_FRAME_SECONDS, (now - this.drawnAt) / 1000);
    this.drawnAt = now;
    this.studio.advance(now);
    if (this.rig.projection.width) this.rig.advance(seconds);
    this.scene.advance(now);
    requestAnimationFrame(this.drawFrame);
  };

  private followMouse(event: PointerEvent) {
    if (event.pointerType !== "mouse") return;
    const path = event.composedPath();
    const isOnControls = path.some((target) =>
      ["CIRCADIA-DAY", "HEADER", "CIRCADIA-TRAY"].includes((target as Element).tagName),
    );
    this.shortcuts.mousePoint = isOnControls ? null : screenPointOf(event);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-app": App;
  }
}
