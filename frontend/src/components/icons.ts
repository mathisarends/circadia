import { html, svg, type SVGTemplateResult } from "lit";
import type { LampKind } from "../home/types";

const icon = (shapes: SVGTemplateResult) =>
  html`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${shapes}</svg>`;

export const LAMP_ICONS: Record<LampKind, ReturnType<typeof icon>> = {
  ceiling: icon(svg`<path d="M5 3h14M12 3v7" /><circle cx="12" cy="14.5" r="4.5" />`),
  table: icon(svg`<path d="M9 5h6l2.5 7h-11ZM12 12v5M8 17h8M3 21h18" />`),
  floor: icon(svg`<path d="M9.5 2h5l2 6h-9ZM12 8v13M8 21h8" />`),
};

export const ICONS = {
  heating: icon(
    svg`<path d="M9 13.5V5a3 3 0 0 1 6 0v8.5a5 5 0 1 1-6 0ZM12 9v8"/><circle cx="12" cy="17" r="1" />`,
  ),
  sensor: icon(svg`<circle cx="12" cy="12" r="2.5" /><path d="M7 7a7 7 0 0 0 0 10M17 7a7 7 0 0 1 0 10" />`),
  room: icon(svg`<path d="M4 4h16v16H4ZM12 8.5v7M8.5 12h7" />`),
  door: icon(svg`<path d="M3 21h18M6 21V3h12v18M14.5 12v1" />`),
  bin: icon(svg`<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" />`),
  pen: icon(svg`<path d="M4 20l1-4L16 5l3 3L8 19ZM13.5 7.5l3 3" />`),
  back: icon(svg`<path d="M15 5l-7 7 7 7" />`),
  undo: icon(svg`<path d="M4 9h10a6 6 0 0 1 0 12h-3M4 9l5-5M4 9l5 5" />`),
  plus: icon(svg`<path d="M12 5v14M5 12h14" />`),
  play: icon(svg`<path d="M8 5.5v13l11-6.5Z" fill="currentColor" />`),
  pause: icon(svg`<path d="M9 6v12M15 6v12" />`),
  sun: icon(
    svg`<circle cx="12" cy="12" r="5" /><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5" />`,
  ),
};
