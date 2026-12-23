import { css, html, nothing } from "lit";
import { customElement } from "lit/decorators.js";
import { StudioElement } from "./studio-element";

@customElement("circadia-notice")
export class NoticeElement extends StudioElement {
  static override styles = css`
    :host {
      position: absolute;
      top: 22px;
      right: 0;
      left: 0;
      z-index: 5;
      display: grid;
      justify-items: center;
      padding: 0 14px;
      pointer-events: none;
    }
    div {
      max-width: 520px;
      padding: 11px 18px;
      border: 1px solid #ffb45c80;
      border-radius: 22px;
      background: var(--glass-dense);
      font-weight: 600;
      text-align: center;
      pointer-events: auto;
    }
    small {
      display: block;
      margin-top: 2px;
      color: var(--text-soft);
      font-size: 13px;
      font-weight: 450;
      overflow-wrap: anywhere;
    }
    @media (max-width: 620px) {
      :host {
        top: 72px;
      }
    }
  `;

  override render() {
    const { notices } = this.studio;
    const { shown } = notices;
    if (!shown) return nothing;
    return html`
      <div role="status" @click=${() => notices.dismiss()}>
        ${shown.text}${shown.reason ? html`<small>${shown.reason}</small>` : nothing}
      </div>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-notice": NoticeElement;
  }
}
