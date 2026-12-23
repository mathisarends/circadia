import { css, html, LitElement, type PropertyValues } from "lit";
import { customElement, property, query } from "lit/decorators.js";

const LONGEST_NAME = 28;

@customElement("circadia-editable-name")
export class EditableName extends LitElement {
  static override styles = css`
    :host {
      display: inline-block;
      min-width: 0;
    }
    span {
      display: block;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    input {
      display: block;
      min-width: 1ch;
      padding: 0;
      border: 0;
      border-radius: 6px;
      outline: 2px solid var(--accent);
      outline-offset: 4px;
      background: none;
      color: inherit;
      font: inherit;
      letter-spacing: inherit;
      field-sizing: content;
      user-select: text;
      -webkit-user-select: text;
    }
  `;

  @property() value = "";
  @property({ type: Boolean, reflect: true }) editing = false;
  @query("input") private readonly input!: HTMLInputElement | null;
  private isOpen = false;

  protected override updated(changed: PropertyValues<this>) {
    if (!changed.has("editing")) return;
    this.isOpen = this.editing;
    this.input?.focus();
    this.input?.select();
  }

  override render() {
    if (!this.editing) return html`<span>${this.value}</span>`;
    return html`<input
      aria-label="Name"
      maxlength=${LONGEST_NAME}
      size=${Math.max(1, this.value.length)}
      .value=${this.value}
      @keydown=${this.handleKey}
      @blur=${() => this.finish(true)}
    />`;
  }

  private handleKey(event: KeyboardEvent) {
    event.stopPropagation();
    if (event.key === "Enter") this.finish(true);
    else if (event.key === "Escape") this.finish(false);
  }

  private finish(isAccepted: boolean) {
    if (!this.isOpen) return;
    this.isOpen = false;
    const typed = this.input!.value.replace(/\s+/g, " ").trim();
    if (isAccepted && typed && typed !== this.value)
      this.dispatchEvent(new CustomEvent<string>("renamed", { detail: typed }));
    this.dispatchEvent(new Event("editing-ended"));
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "circadia-editable-name": EditableName;
  }
}
