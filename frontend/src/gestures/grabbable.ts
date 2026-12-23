import { noChange } from "lit";
import { Directive, directive, type ElementPart } from "lit/directive.js";
import { distanceBetween, screenPointOf, type Drag, type ScreenPoint } from "./drag";

const DRAG_STARTS_AFTER = 5;

export interface GrabOptions {
  startsAfter?: number;
  allowsRightButton?: boolean;
  press?(event: PointerEvent): boolean | void;
  begin(start: ScreenPoint, now: ScreenPoint, event: PointerEvent): Drag | null;
  tap?(event: PointerEvent): void;
}

class GrabbableDirective extends Directive {
  private options!: GrabOptions;
  private element: HTMLElement | null = null;
  private start: ScreenPoint | null = null;
  private hasMoved = false;
  private drag: Drag | null = null;

  render(_options: GrabOptions) {
    return noChange;
  }

  override update(part: ElementPart, [options]: [GrabOptions]) {
    this.options = options;
    if (this.element) return noChange;
    this.element = part.element as HTMLElement;
    this.element.addEventListener("pointerdown", (event) => this.press(event));
    this.element.addEventListener("pointermove", (event) => this.move(event));
    this.element.addEventListener("pointerup", (event) => this.release(event, false));
    this.element.addEventListener("pointercancel", (event) => this.release(event, true));
    return noChange;
  }

  private press(event: PointerEvent) {
    if (this.start || (event.button === 2 ? !this.options.allowsRightButton : event.button)) return;
    if (this.options.press?.(event) === false) return;
    event.preventDefault();
    this.element!.setPointerCapture(event.pointerId);
    this.start = screenPointOf(event);
    this.hasMoved = false;
  }

  private move(event: PointerEvent) {
    if (!this.start) return;
    const point = screenPointOf(event);
    if (!this.hasMoved) {
      if (distanceBetween(point, this.start) < (this.options.startsAfter ?? DRAG_STARTS_AFTER)) return;
      this.hasMoved = true;
      this.drag = this.options.begin(this.start, point, event);
    }
    this.drag?.move(point);
  }

  private release(event: PointerEvent, isCancelled: boolean) {
    if (!this.start) return;
    const { drag, hasMoved } = this;
    this.start = this.drag = null;
    if (hasMoved) drag?.end(isCancelled);
    else if (!isCancelled) this.options.tap?.(event);
  }
}

export const grabbable = directive(GrabbableDirective);
