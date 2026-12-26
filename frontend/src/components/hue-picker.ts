import { css, html, nothing } from "lit";
import { customElement } from "lit/decorators.js";
import type { RoomLight } from "../home/types";
import { baseStyles, buttonStyles } from "./shared-styles";
import { StudioElement } from "./studio-element";

@customElement("circadia-hue-picker")
export class HuePicker extends StudioElement {
  static override styles = [
    baseStyles,
    buttonStyles,
    css`
      button {
        font-size: 14px;
      }
      button.active {
        color: var(--accent);
      }
      [popover] {
        position: fixed;
        inset: 78px 24px auto auto;
        margin: 0;
        width: min(320px, calc(100vw - 28px));
        max-height: calc(100dvh - 100px);
        padding: 18px;
        border: 1px solid var(--border);
        border-radius: 20px;
        background: #222638f7;
        box-shadow: 0 14px 42px #0005;
        color: var(--text);
        font-size: 14px;
        color-scheme: dark;
      }
      [popover]:popover-open {
        display: grid;
        gap: 14px;
      }
      label {
        display: flex;
        align-items: center;
        gap: 8px;
      }
      select {
        width: 100%;
        padding: 10px;
        font: inherit;
        border-radius: 10px;
        border: 1px solid var(--border);
        background: var(--glass);
        color: inherit;
      }
      option {
        background: #222638;
      }
      input {
        accent-color: var(--accent);
        margin: 0;
      }
      input[type="range"] {
        width: 100%;
      }
      summary {
        cursor: pointer;
        color: var(--text-soft);
      }
      details label {
        margin-top: 12px;
      }
      details button {
        margin-left: auto;
        color: var(--accent);
      }
      output {
        margin-left: auto;
        font-variant-numeric: tabular-nums;
        color: var(--accent);
      }
      small {
        color: var(--text-soft);
        line-height: 1.45;
      }
      @media (max-width: 620px) {
        [popover] {
          top: 126px;
          right: 14px;
          max-height: calc(100dvh - 140px);
        }
        .pill {
          padding-inline: 12px;
        }
      }
    `,
  ];

  private sliding = false;

  override render() {
    const {
      view: { room },
      shownPhase: phase,
    } = this.studio;
    const light = room.draft[phase.id];
    const scenes = Object.entries(room.hueScenes ?? {});
    const active = light.hueBase;
    const set = (next: RoomLight, remember = true) =>
      this.studio.lightEditor.setPhaseLight(room, phase.id, next, remember);
    const selectScene = ({ value }: HTMLSelectElement) => {
      const original = room.applied[phase.id];
      if (original && (original.hueBase ?? "") === value) set(structuredClone(original));
      else if (value) set({ hueBase: value, brightness: 100, warmth: 50 });
      else set({ brightness: light.brightness, warmth: 50 });
    };
    const resetLamp = (id: string) => {
      const lamps = { ...light.lamps };
      delete lamps[id];
      set({ ...light, lamps: Object.keys(lamps).length ? lamps : undefined });
    };
    return html`
      <button class="pill ${active ? "active" : ""}" popovertarget="hue" aria-label="Hue-Szene auswählen">
        Hue
      </button>
      <section id="hue" popover="auto" @keydown=${(event: KeyboardEvent) => event.stopPropagation()}>
        <strong>${phase.name} · ${room.name}</strong>
        <select
          aria-label="Hue-Szene"
          @change=${(event: Event) => selectScene(event.target as HTMLSelectElement)}
        >
          <option value="" .selected=${!active}>Eigenes Licht</option>
          ${scenes.map(([id, name]) => html`<option value=${id} .selected=${active === id}>${name}</option>`)}
        </select>
        ${
          active
            ? html`
                <label for="level"
                  >${light.absolute || light.dynamic ? "Helligkeit" : "Anteil der Szene"}<output
                    >${Math.round(light.brightness)} %</output
                  ></label
                >
                <input
                  id="level"
                  type="range"
                  min="1"
                  max="100"
                  .value=${String(light.brightness)}
                  @input=${(event: Event) => {
                    const brightness = (event.target as HTMLInputElement).valueAsNumber;
                    set({ ...light, brightness, absolute: light.dynamic || light.absolute }, !this.sliding);
                    this.sliding = true;
                  }}
                  @change=${() => {
                    this.sliding = false;
                  }}
                />
                ${
                  light.dynamic
                    ? nothing
                    : html` <label
                        ><input
                          type="checkbox"
                          .checked=${!!light.absolute}
                          @change=${() => set({ ...light, absolute: !light.absolute })}
                        />Absolute Helligkeit</label
                      >`
                }
                ${
                  !light.adaptive && !light.lamps
                    ? html`
                        <label
                          ><input
                            type="checkbox"
                            .checked=${!!light.dynamic}
                            @change=${() => set({ ...light, dynamic: !light.dynamic, absolute: light.absolute || light.brightness !== 100 })}
                          />Dynamische Farben</label
                        >
                      `
                    : nothing
                }
                ${
                  room.canAdapt && !light.dynamic
                    ? html`
                        <label
                          ><input
                            type="checkbox"
                            .checked=${!!light.adaptive}
                            @change=${() => set({ ...light, adaptive: !light.adaptive })}
                          />An Tageslicht anpassen</label
                        >
                      `
                    : nothing
                }
                ${
                  !light.dynamic && room.lamps.length
                    ? html`
                        <details>
                          <summary>Einzelne Lampen</summary>
                          ${room.lamps.map(({ id, name }) => {
                            const own = light.lamps?.[id];
                            return html`<label>
                              <input
                                type="checkbox"
                                .checked=${own?.brightness === 0}
                                @change=${() =>
                                  own?.brightness === 0
                                    ? resetLamp(id)
                                    : set({
                                        ...light,
                                        lamps: { ...light.lamps, [id]: { brightness: 0, warmth: 0 } },
                                      })}
                              />
                              ${name} aus
                              ${own && own.brightness > 0 ? html`<button @click=${() => resetLamp(id)}>Wie Szene</button>` : nothing}
                            </label>`;
                          })}
                        </details>
                      `
                    : nothing
                }
                <small
                  >Die Vorschau zeigt die Helligkeit schematisch. Farben und Bewegung siehst du auf den
                  Hue-Lampen.</small
                >
              `
            : nothing
        }
      </section>
    `;
  }
}
