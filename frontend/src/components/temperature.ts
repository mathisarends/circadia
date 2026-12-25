import { css, html, nothing } from "lit";
import { clockText } from "../core/clock";
import type { Room } from "../home/types";
import type { Studio } from "../studio/studio";

const degrees = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 1 });
const celsius = (value: number) => `${degrees.format(value)} °C`;

export const temperatureStyles = css`
  .temperature {
    color: var(--accent);
    font-size: 14px;
    font-weight: 560;
    white-space: nowrap;
  }
`;

export function temperatureLabel({ home, shownTime, simulation }: Studio, room: Room) {
  const away = simulation.isAway;
  const target = home.temperatureAt(room, shownTime, away);
  if (target === null) return nothing;
  const schedule = home.heating.get(room.id) ?? [];
  const heading = away ? "Heizplan bei Abwesenheit" : "Heizplan für zu Hause";
  const entries = schedule.map(
    (step) => `${clockText(step.minute)} · ${celsius(away ? step.away : step.home)}`,
  );
  const title = [heading, ...entries].join("\n");
  return html`<span class="temperature" title=${title} aria-label=${`Solltemperatur ${celsius(target)}`}>
    ${celsius(target)}
  </span>`;
}
