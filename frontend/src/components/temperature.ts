import { css, html, nothing } from "lit";
import { clockText } from "../core/clock";
import type { Room } from "../home/types";
import type { Studio } from "../studio/studio";

const degrees = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 1 });
const celsius = (value: number) => `${degrees.format(value)} °C`;

const advice: Record<string, string> = {
  airing: "Lüften erkannt",
  normal: "Luftfeuchte im Rahmen",
  wait: "Erhöhte Luftfeuchte wird beobachtet",
  outside_humid: "Draußen ist es nicht trocken genug",
  ventilate: "Jetzt lüften",
  unknown: "Keine aktuelle Lüftungsempfehlung",
};

export const temperatureStyles = css`
  .climate {
    display: grid;
    font-size: 12px;
    line-height: 1.24;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
    text-align: left;
  }
  .climate small {
    font-size: 11px;
    font-weight: 500;
    color: var(--text-soft);
  }
  .climate .notice {
    color: var(--accent);
    font-weight: 650;
  }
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
  const air = home.climate.get(room.id);
  if (!air && target === null) return nothing;
  const schedule = home.heating.get(room.id) ?? [];
  const heading = away ? "Heizplan bei Abwesenheit" : "Heizplan für zu Hause";
  const entries = schedule.map(
    (step) => `${clockText(step.minute)} · ${celsius(away ? step.away : step.home)}`,
  );
  const title = [heading, ...entries].join("\n");
  if (air) {
    const live =
      [
        air.temperature !== null && celsius(air.temperature),
        air.humidity !== null && `${degrees.format(air.humidity)} %`,
      ]
        .filter(Boolean)
        .join(" · ") || "Keine Messwerte";
    const plan = target === null ? "" : `Soll ${celsius(target)}`;
    const hint = advice[air.advice];
    const notice = air.advice === "ventilate" || air.advice === "airing";
    const detail = [`Live ${live}`, hint, plan, target !== null && title, "Wetterdaten von Open-Meteo"]
      .filter(Boolean)
      .join("\n");
    return html`<span class="climate" title=${detail} aria-label=${detail}>
      <span>${live}</span>
      <small
        >${plan}${notice ? html`<span class="notice">${plan ? " · " : ""}${hint}</span>` : nothing}</small
      >
    </span>`;
  }
  if (target === null) return nothing;
  return html`<span class="temperature" title=${title} aria-label=${`Solltemperatur ${celsius(target)}`}>
    ${celsius(target)}
  </span>`;
}
