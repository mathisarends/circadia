import { Moon, MoonStar, Pause, PersonStanding, Play, Sun, Sunrise } from "lucide-react";
import { useState } from "react";
import { clock, timeOfDay, title, type Scenario } from "./scenario";

const ticks = Array.from({ length: 9 }, (_, i) => Math.min(1439, i * 180));
const icons = { Morgen: Sunrise, Tag: Sun, Abend: Moon, Nacht: MoonStar };

type Props = {
  scenario: Scenario;
  phase?: string | null;
  change: (values: Partial<Scenario>) => void;
  playing: boolean;
  onPlay: () => void;
  maxLux: number;
};

export function Timeline({ scenario, phase, change, playing, onPlay, maxLux }: Props) {
  const { minute, occupied, lux } = scenario;
  const [luxText, setLuxText] = useState<string>();
  const [extendedRange, setExtendedRange] = useState(0);
  const limit = Math.max(maxLux, extendedRange, lux);
  const period = timeOfDay(minute, phase);
  const Icon = icons[period];
  const day = period === "Tag" ? 1 : period === "Morgen" ? 0.65 : 0;
  const playLabel = playing ? "Wiedergabe pausieren" : "Tagesverlauf abspielen";

  return (
    <section className="simulator" aria-label="Simulation einstellen">
      <div className="landscape">
        <div className="scenery day" style={{ opacity: day }} />
        <div className="scenery night" style={{ opacity: period === "Nacht" ? 1 : 0 }} />
        <div className="sky-shade" />
        <div className="time">
          <time>{clock(minute)}</time>
          <div>
            <Icon size={20} />
            {phase ? title(phase) : period}
          </div>
        </div>
        <div className="player">
          <button className="play" aria-label={playLabel} title={playLabel} onClick={onPlay}>
            {playing ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}
          </button>
          <div className="scrubber">
            <div className="ticks" />
            <input
              type="range"
              min="0"
              max="1439"
              step="1"
              value={minute}
              aria-label="Uhrzeit"
              aria-valuetext={clock(minute) + " Uhr"}
              onChange={(e) => change({ minute: e.currentTarget.valueAsNumber })}
            />
            <div className="hours">
              {ticks.map((tick) => (
                <button key={tick} onClick={() => change({ minute: tick })}>
                  {clock(tick)}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="conditions">
        <button
          className="presence"
          role="switch"
          aria-checked={occupied}
          aria-label="Jemand betritt den Raum"
          onClick={() => change({ occupied: !occupied })}
        >
          <div className="condition-icon">
            <PersonStanding />
          </div>
          <div className="condition-copy">
            <b>Anwesenheit</b>
            <span>{occupied ? "Jemand betritt den Raum" : "Der Raum bleibt leer"}</span>
          </div>
          <span className="switch" />
        </button>
        <div className="daylight">
          <div className="condition-icon">
            <Sun />
          </div>
          <label htmlFor="lux">Tageslicht</label>
          <input
            id="lux"
            type="range"
            min="0"
            max={limit}
            step="1"
            value={lux}
            aria-valuetext={lux + " Lux"}
            onChange={(e) => change({ lux: e.currentTarget.valueAsNumber })}
            style={{ backgroundSize: (lux / limit) * 100 + "% 100%" }}
          />
          <label className="lux-value">
            <input
              type="text"
              inputMode="numeric"
              aria-label="Luxwert"
              value={luxText ?? lux}
              style={{ width: Math.max(1, String(luxText ?? lux).length) + "ch" }}
              onFocus={(e) => e.currentTarget.select()}
              onChange={(e) => {
                const value = e.currentTarget.value;
                if (!/^[0-9]{0,6}$/.test(value)) return;
                setLuxText(value);
                if (value) {
                  setExtendedRange(Number(value));
                  change({ lux: Number(value) });
                }
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") e.currentTarget.blur();
              }}
              onBlur={() => setLuxText(undefined)}
            />
            lx
          </label>
        </div>
      </div>
    </section>
  );
}
