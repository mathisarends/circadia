import { css, html, nothing } from "lit";
import { customElement, query } from "lit/decorators.js";
import { classMap } from "lit/directives/class-map.js";
import "./editable-name";
import "./hue-picker";
import { ICONS } from "./icons";
import { baseStyles, binStyles, buttonStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";
import { temperatureLabel, temperatureStyles } from "./temperature";

@customElement("circadia-header")
export class Header extends StudioElement {
  static override styles = [
    baseStyles,
    buttonStyles,
    binStyles,
    temperatureStyles,
    css`
      :host {
        position: absolute;
        inset: 0 0 auto;
        display: block;
        pointer-events: none;
      }
      header {
        display: flex;
        align-items: center;
        gap: 14px;
        padding: 20px 24px;
      }
      header > * {
        pointer-events: auto;
      }
      .title {
        display: flex;
        align-items: center;
        gap: 8px;
        min-width: 0;
        margin: 0 auto 0 0;
        text-shadow: 0 1px 14px #0009;
      }
      h1 {
        min-width: 0;
        margin: 0;
        padding-bottom: 2px;
        font-size: 27px;
        font-weight: 650;
        letter-spacing: -0.02em;
        line-height: 1.1;
        cursor: text;
      }
      circadia-editable-name {
        display: block;
      }
      .tool {
        --icon-size: 19px;
        display: grid;
        flex: none;
        place-items: center;
        width: 38px;
        height: 38px;
        border-radius: 50%;
        color: var(--text-soft);
      }
      .tool:hover {
        background: var(--glass-hover);
        color: #fff;
      }
      .presence {
        font-size: 14px;
      }
      .presence[aria-checked="true"] .icon {
        color: var(--accent);
      }
      .changes {
        display: flex;
        gap: 10px;
      }
      .home .changes {
        margin-right: 176px;
      }
      .apply {
        border-color: transparent;
        background: var(--text);
        color: var(--text-dark);
      }
      .apply:hover {
        background: #fff;
      }
      .led {
        width: 10px;
        height: 10px;
        border-radius: 50%;
        background: #ffffff59;
        transition: background 0.2s;
      }
      .live[aria-checked="true"] {
        border-color: transparent;
        background: var(--accent);
        box-shadow: 0 0 34px -4px var(--accent);
        color: #2a1800;
      }
      .live[aria-checked="true"] .led {
        background: #d9480f;
        box-shadow: 0 0 0 5px #d9480f33;
        animation: live 1.5s infinite;
      }
      @keyframes live {
        50% {
          box-shadow: 0 0 0 1px #d9480f33;
        }
      }
      @media (max-width: 620px) {
        header {
          gap: 10px;
          padding: 14px;
        }
        .title {
          gap: 4px;
        }
        h1 {
          font-size: 21px;
        }
        .changes {
          position: absolute;
          top: 72px;
          right: 14px;
        }
        .home .changes {
          top: 14px;
          margin-right: 0;
        }
      }
    `,
  ];

  @query(".changes") private readonly changes!: HTMLElement | null;

  readonly measureChanges = () => {
    const box = this.changes?.getBoundingClientRect();
    return box?.width ? box : null;
  };

  override render() {
    const { studio } = this;
    const { home, live, navigation, view, canUndo, isAtHome } = studio;
    return html`
      <header class=${classMap({ home: isAtHome })}>
        <button
          class="round"
          aria-label="Zur ganzen Wohnung"
          ?hidden=${isAtHome}
          @click=${() => navigation.showHome()}
        >
          ${ICONS.back}
        </button>
        <div class="title">${isAtHome ? this.renderPresence() : this.renderName()}</div>
        ${
          !isAtHome && Object.keys(view.room.hueScenes ?? {}).length
            ? html`<circadia-hue-picker></circadia-hue-picker>`
            : nothing
        }
        <div class="changes">
          <button
            class="round undo"
            aria-label="Letzte Änderung zurücknehmen"
            title="Zurück"
            ?hidden=${!canUndo}
            @click=${() => studio.undo()}
          >
            ${ICONS.undo}
          </button>
          <button class="pill apply" ?hidden=${!home.hasUnappliedChanges} @click=${() => studio.applyDraft()}>
            Übernehmen
          </button>
        </div>
        <button
          class="pill live"
          role="switch"
          aria-checked=${live.room === view.room ? "true" : "false"}
          aria-label="Auf den Lampen im Raum zeigen"
          ?hidden=${isAtHome}
          @click=${() => live.toggle(view.room)}
        >
          <i class="led"></i>Live
        </button>
      </header>
    `;
  }

  private renderPresence() {
    const { home, simulation } = this.studio;
    if (!home.rooms.some((room) => home.heating.has(room.id))) return nothing;
    return html`<button
      class="pill presence"
      role="switch"
      aria-checked=${simulation.isAway ? "false" : "true"}
      aria-label="Heizvorschau mit jemandem zu Hause"
      title="Heizvorschau für Zuhause oder Abwesenheit umschalten"
      @click=${() => simulation.toggleAway()}
    >
      ${ICONS.heating} ${simulation.isAway ? "Unterwegs" : "Zu Hause"}
    </button>`;
  }

  private renderName() {
    const { home, view, navigation, arranging } = this.studio;
    const { room } = view;
    const isTyping = view.renamingRoom === room;
    const startRenaming = () => navigation.startRenaming(room);
    return html`
      <h1 title="Umbenennen" @click=${startRenaming}>
        <circadia-editable-name
          .value=${room.name}
          .editing=${isTyping}
          @renamed=${({ detail }: CustomEvent<string>) => arranging.renameRoom(room, detail)}
          @editing-ended=${() => navigation.stopRenaming()}
        ></circadia-editable-name>
      </h1>
      ${isTyping ? nothing : temperatureLabel(this.studio, room)}
      ${
        isTyping
          ? html`<button
              class="bin"
              aria-label="Raum entfernen"
              title="Raum entfernen"
              ?hidden=${home.rooms.length < 2}
              @pointerdown=${(event: Event) => event.preventDefault()}
              @mousedown=${(event: Event) => event.preventDefault()}
              @click=${() => arranging.removeRoom(room)}
            >
              ${ICONS.bin}
            </button>`
          : html`<button class="tool" aria-label="Raum umbenennen" title="Umbenennen" @click=${startRenaming}>
              ${ICONS.pen}
            </button>`
      }
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-header": Header;
  }
}
