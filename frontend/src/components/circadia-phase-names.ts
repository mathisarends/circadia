import { css, html } from "lit";
import { customElement, property, queryAll } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import { repeat } from "lit/directives/repeat.js";
import { styleMap } from "lit/directives/style-map.js";
import { DAY_MINUTES } from "../core/clock";
import { translate } from "../core/dom";
import { clamp } from "../core/numbers";
import { spreadOut } from "../day/strip-layout";
import type { StripScale } from "../day/strip-scale";
import type { Phase } from "../home/types";
import "./circadia-editable-name";
import type { EditableName } from "./circadia-editable-name";
import { baseStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

const ABOVE_STRIP_END = 26;
const EDGE_GAP = 6;
const ROOM_FOR_EDGES = 14;

@customElement("circadia-phase-names")
export class PhaseNames extends StudioElement {
  static override styles = [
    baseStyles,
    css`
      :host {
        display: contents;
      }
      .name {
        position: absolute;
        top: 0;
        left: 0;
        z-index: 2;
        padding: 2px 3px;
        color: #ffffff9c;
        font-size: 13.5px;
        font-weight: 600;
        text-shadow: 0 1px 6px #000;
        white-space: nowrap;
        cursor: text;
        transition: color 0.2s;
        translate: -50% 0;
      }
      .name.here {
        color: var(--text);
      }
      circadia-editable-name {
        display: block;
      }
      @media (max-width: 620px) {
        .name {
          font-size: 12.5px;
        }
      }
    `,
  ];

  @property({ attribute: false }) scale!: StripScale;
  @property({ attribute: false }) middles: number[] = [];
  @queryAll(".name") private readonly tags!: NodeListOf<HTMLElement>;
  @queryAll("circadia-editable-name") private readonly names!: NodeListOf<EditableName>;

  private get starts() {
    return this.studio.home.phases.map(({ start }) => this.scale.xOfTime(start));
  }

  private get ends() {
    return [...this.starts.slice(1), this.scale.xOfMinutes(DAY_MINUTES)];
  }

  protected override async updated() {
    await Promise.all([...this.names].map((name) => name.updateComplete));
    this.placeTags();
  }

  override render() {
    const { studio, starts, ends } = this;
    return repeat(
      studio.home.phases,
      ({ id }) => id,
      (phase, index) => this.renderName(phase, ends[index] - starts[index]),
    );
  }

  private renderName(phase: Phase, phaseWidth: number) {
    const { studio, scale } = this;
    const isEditing = studio.view.renamingPhaseId === phase.id;
    const isFree = scale.isNarrow || isEditing;
    const startRenaming = () => this.setRenaming(phase.id);
    return html`
      <div
        class=${classMap({ name: true, here: phase.id === studio.shownPhase.id })}
        role="button"
        tabindex=${isEditing ? -1 : 0}
        aria-label="${phase.name} umbenennen"
        style=${styleMap({ maxWidth: isFree ? "none" : `${Math.max(0, phaseWidth - ROOM_FOR_EDGES)}px` })}
        @click=${startRenaming}
        @keydown=${(event: KeyboardEvent) => {
          if (event.key !== "Enter") return;
          event.preventDefault();
          startRenaming();
        }}
      >
        <circadia-editable-name
          .value=${phase.name}
          .editing=${isEditing}
          @renamed=${({ detail }: CustomEvent<string>) => studio.phaseEditor.rename(phase.id, detail)}
          @editing-ended=${() => this.setRenaming(null)}
        ></circadia-editable-name>
      </div>
    `;
  }

  private setRenaming(phaseId: string | null) {
    this.studio.view.renamingPhaseId = phaseId;
    this.studio.changed();
  }

  private placeTags() {
    const { scale, middles, starts, ends } = this;
    const tags = [...this.tags];
    const widths = tags.map((tag) => tag.offsetWidth);
    const insidePhase = (x: number, index: number) => {
      const left = starts[index] + widths[index] / 2 + EDGE_GAP;
      return clamp(x, left, Math.max(left, ends[index] - widths[index] / 2 - EDGE_GAP));
    };
    const positions = scale.isNarrow
      ? spreadOut(
          middles,
          widths.map((width) => width + EDGE_GAP),
          scale.width,
        )
      : middles.map(insidePhase);
    tags.forEach((tag, index) => {
      tag.style.transform = translate(positions[index], scale.height - ABOVE_STRIP_END);
    });
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-phase-names": PhaseNames;
  }
}
