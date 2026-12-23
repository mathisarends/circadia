import { css, html } from "lit";
import { customElement, property, query } from "lit/decorators.js";
import { styleMap } from "lit/directives/style-map.js";
import { CoursePainter } from "../day/course-painter";
import type { StripScale } from "../day/strip-scale";
import { StudioElement } from "./studio-element";

@customElement("circadia-course")
export class Course extends StudioElement {
  static override styles = css`
    :host {
      display: block;
    }
    canvas {
      display: block;
      width: 100%;
      cursor: pointer;
    }
  `;

  @property({ attribute: false }) scale!: StripScale;
  @query("canvas") private readonly canvas!: HTMLCanvasElement;
  private painter?: CoursePainter;

  protected override updated() {
    this.painter ??= new CoursePainter(this.canvas, this.studio);
    if (this.scale.width) this.painter.paint(this.scale);
  }

  override render() {
    return html`<canvas
      data-part="course"
      aria-hidden="true"
      style=${styleMap({ height: `${this.scale.height}px` })}
    ></canvas>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-course": Course;
  }
}
