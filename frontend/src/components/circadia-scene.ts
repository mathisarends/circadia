import { css, html } from "lit";
import { customElement, query } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { styleMap } from "lit/directives/style-map.js";
import { blurFocusedElement } from "../core/dom";
import { screenPointOf, type ScreenPoint } from "../gestures/drag";
import { grabbable, type GrabOptions } from "../gestures/grabbable";
import { FINGER_REACH, gripNear, MOUSE_REACH, resizeCursor, roomUnder, type Grip } from "../gestures/grips";
import { RoomDrag } from "../gestures/room-drag";
import { TurnDrag } from "../gestures/turn-drag";
import type { Room } from "../home/types";
import { SceneView } from "../scene/scene-view";
import { baseStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

const DRAG_STARTS_AFTER = 6;

@customElement("circadia-scene")
export class SceneElement extends StudioElement {
  static override styles = [
    baseStyles,
    css`
      :host,
      canvas {
        position: absolute;
        inset: 0;
        display: block;
        width: 100%;
        height: 100%;
      }
      canvas {
        cursor: grab;
        touch-action: none;
      }
      canvas.turning {
        cursor: grabbing;
      }
    `,
  ];

  sceneView!: SceneView;
  @query("canvas") private readonly canvas!: HTMLCanvasElement;
  private cursor = "";
  private readonly gestures: GrabOptions = {
    startsAfter: DRAG_STARTS_AFTER,
    allowsRightButton: true,
    press: blurFocusedElement,
    begin: (start, _, event) => this.beginDrag(start, event),
    tap: (event) => this.tap(event),
  };

  resize() {
    this.sceneView.resize();
  }

  advance(now: number) {
    this.sceneView.advance(now);
  }

  protected override firstUpdated() {
    this.sceneView = new SceneView(this.canvas, this.studio, this.rig);
  }

  override render() {
    const isTurning = this.studio.drag?.kind === "turn";
    return html`
      <canvas
        class=${classMap({ turning: isTurning })}
        style=${styleMap({ cursor: isTurning ? "" : this.cursor })}
        aria-hidden="true"
        ${grabbable(this.gestures)}
        @contextmenu=${(event: Event) => event.preventDefault()}
        @pointermove=${this.hover}
        @pointerleave=${this.leave}
      ></canvas>
    `;
  }

  private roomUnder(point: ScreenPoint) {
    return roomUnder(this.rig.projection, this.studio.home.rooms, point);
  }

  private gripNear(point: ScreenPoint, reach: number) {
    return gripNear(this.rig.projection, this.studio.home.rooms, point, reach);
  }

  private beginDrag(start: ScreenPoint, event: PointerEvent) {
    const { studio, rig } = this;
    const isRightButton = Boolean(event.buttons & 2);
    const grip =
      studio.isAtHome && !isRightButton
        ? this.gripNear(start, event.pointerType === "mouse" ? MOUSE_REACH : FINGER_REACH)
        : null;
    const room = studio.isAtHome && !isRightButton ? (grip?.room ?? this.roomUnder(start)) : null;
    rig.stop();
    return studio.begin(
      room ? new RoomDrag(studio, rig.projection, room, start, { grip }) : new TurnDrag(studio, rig, start),
    );
  }

  private tap(event: PointerEvent) {
    const isRightButton = event.button === 2;
    if (isRightButton) return;
    const { view, navigation, isAtHome } = this.studio;
    if (view.lamp || view.phaseId) {
      view.phaseId = null;
      return navigation.chooseLamp(null);
    }
    const room = this.roomUnder(screenPointOf(event));
    if (room && (isAtHome || room !== view.room)) navigation.showRoom(room);
    else if (!room && !isAtHome) navigation.showHome();
  }

  private hover(event: PointerEvent) {
    const { studio, rig } = this;
    if (event.pointerType !== "mouse" || event.buttons || studio.drag) return;
    const point = screenPointOf(event);
    const grip = studio.isAtHome ? this.gripNear(point, MOUSE_REACH) : null;
    const room = grip?.room ?? (studio.isAtHome ? this.roomUnder(point) : null);
    this.setCursor(grip ? resizeCursor(rig.projection, grip) : room ? "move" : "");
    this.highlight(room, grip);
  }

  private leave() {
    if (!this.studio.drag) this.highlight(null, null);
  }

  private setCursor(cursor: string) {
    if (this.cursor === cursor) return;
    this.cursor = cursor;
    this.requestUpdate();
  }

  private highlight(room: Room | null, grip: Grip | null) {
    const { navigation, view } = this.studio;
    const shown = view.highlight?.kind === "grips" ? view.highlight : null;
    const isSameGrip = shown?.grip?.index === grip?.index && shown?.grip?.isCorner === grip?.isCorner;
    if ((shown?.room ?? null) === room && isSameGrip) return;
    navigation.highlight(room && { kind: "grips", room, grip: grip ?? undefined });
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-scene": SceneElement;
  }
}
