import { useEffect, useRef, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  CalendarDays,
  ChevronDown,
  CircleHelp,
  FlaskConical,
  Moon,
  RotateCcw,
  Sun,
  X,
  CalendarClock,
  ShieldCheck,
} from "lucide-react";
import { initial, requestPath, type Home, type Scenario } from "./scenario";
import { Timeline } from "./Timeline";
import { Details, Rooms, Plan } from "./Rooms";
import mark from "./sun.svg";
import "./style.css";

const formatDate = new Intl.DateTimeFormat("de-DE", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

function Modal({ close, children }: { close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = ref.current!;
    element.showModal();
    return () => element.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby="modal-title"
      onCancel={close}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div className="modal-body">
        <button className="close" aria-label="Schließen" onClick={close}>
          <X size={19} />
        </button>
        {children}
      </div>
    </dialog>
  );
}

function useSimulation(scenario: Scenario) {
  const [home, setHome] = useState<Home>();
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const lastSent = useRef(0);
  const path = requestPath(scenario);
  useEffect(() => {
    const controller = new AbortController();
    // Sample a moving slider during the drag, then always fetch its final value.
    const timer = window.setTimeout(
      async () => {
        lastSent.current = performance.now();
        try {
          const response = await fetch(path, { signal: controller.signal });
          if (!response.ok) throw new Error();
          const result: Home = await response.json();
          if (!controller.signal.aborted) {
            setHome(result);
            setError(false);
          }
        } catch {
          if (!controller.signal.aborted) setError(true);
        }
      },
      Math.max(0, lastSent.current + 50 - performance.now()),
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [path, attempt]);
  return { home, error, retry: () => setAttempt((n) => n + 1) };
}

function App() {
  const [scenario, setScenario] = useState(initial);
  const [plan, setPlan] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [resetId, setResetId] = useState(0);
  const [light, setLight] = useState(() => localStorage.getItem("theme") === "light");
  const [modal, setModal] = useState<string>();
  const { home, error, retry } = useSimulation(scenario);
  const selected = home?.rooms.find((room) => room.room === modal);
  const date = scenario.day || home?.day;
  const maxLux = Math.max(300, ...(home?.rooms.map((r) => Math.ceil(r.threshold_lux ?? 0)) ?? []));

  useEffect(() => {
    document.documentElement.dataset.theme = light ? "light" : "dark";
    localStorage.setItem("theme", light ? "light" : "dark");
  }, [light]);

  useEffect(() => {
    if (!playing || error) return;
    const id = setInterval(() => {
      setScenario((s) => ({ ...s, minute: (s.minute + 5) % 1440 }));
    }, 125);
    return () => clearInterval(id);
  }, [playing, error]);

  function change(values: Partial<Scenario>) {
    setPlaying(false);
    setScenario((s) => ({ ...s, ...values }));
  }

  function seek(minute: number) {
    setModal(undefined);
    setPlan(false);
    change({ minute });
  }

  function open(id: string) {
    setPlaying(false);
    setModal(id);
  }

  return (
    <>
      <header>
        <div className="wrap bar">
          <div className="brand">
            <img src={mark} alt="" />
            Circadia
          </div>
          <nav>
            <button aria-pressed={!plan} onClick={() => setPlan(false)}>
              <FlaskConical />
              Simulation
            </button>
            <button
              aria-pressed={plan}
              onClick={() => {
                setPlan(true);
                setPlaying(false);
              }}
            >
              <CalendarClock />
              Tagesplan
            </button>
          </nav>
          <div className="tools">
            <button
              aria-label={light ? "Dunkles Design" : "Helles Design"}
              onClick={() => setLight(!light)}
            >
              {light ? <Moon /> : <Sun />}
            </button>
            <button aria-label="Hilfe" onClick={() => open("?")}>
              <CircleHelp />
            </button>
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="page-title">
          <h1>{plan ? "Tagesplan" : "Lichtsimulation"}</h1>
          <label className="date">
            <CalendarDays size={17} />
            {date ? formatDate.format(new Date(date)) : "Heute"}
            <ChevronDown size={15} />
            <input
              type="date"
              min="1900-01-01"
              max="2100-12-31"
              aria-label="Datum"
              value={date ?? ""}
              onClick={(e) => e.currentTarget.showPicker?.()}
              onChange={(e) => {
                if (e.currentTarget.validity.valid) change({ day: e.currentTarget.value });
              }}
            />
          </label>
          <button
            className="reset"
            title="Zurücksetzen"
            aria-label="Zurücksetzen"
            onClick={() => {
              change(initial);
              setResetId((n) => n + 1);
            }}
          >
            <RotateCcw size={17} />
            <span>Zurücksetzen</span>
          </button>
        </div>

        {!plan && (
          <Timeline
            key={resetId}
            scenario={scenario}
            phase={home?.phase}
            change={change}
            maxLux={maxLux}
            playing={playing && !error}
            onPlay={() => setPlaying((p) => !p)}
          />
        )}
        {error ? (
          <div className="message" role="alert">
            Die Simulation ist nicht erreichbar. <button onClick={retry}>Erneut versuchen</button>
          </div>
        ) : !home ? (
          <p className="message">Räume werden geladen …</p>
        ) : plan ? (
          <Plan rooms={home.rooms} minute={scenario.minute} seek={seek} />
        ) : (
          <Rooms rooms={home.rooms} open={(room) => open(room.room)} />
        )}
        <footer>
          <ShieldCheck size={16} />
          Die Simulation verändert keine echten Lampen.
        </footer>
      </main>
      {modal && (
        <Modal close={() => setModal(undefined)}>
          {selected ? (
            <Details room={selected} lux={scenario.lux} minute={scenario.minute} seek={seek} />
          ) : (
            <div className="details help">
              <h2 id="modal-title">So funktioniert die Simulation</h2>
              <p>
                Ziehe den Zeitregler oder starte die Wiedergabe. Jeder Zeitpunkt zeigt einen neuen
                Besuch in jedem Raum. Der Tag wiederholt sich nach Mitternacht.
              </p>
              <p>
                Das Tageslicht stellst du unabhängig von der Uhrzeit ein. Probiere verschiedene
                Luxwerte aus, um die Einschaltschwelle jedes Raums zu finden.
              </p>
              <p>
                Wähle einen Raum für die Lichtwerte und den Grund der Entscheidung. Im Tagesplan
                kannst du direkt zu einer Szene springen.
              </p>
              <p>
                Die Vorschau nutzt deinen geladenen YAML-Plan
                {home && " in der Zeitzone " + home.timezone}. Sie verbindet sich weder mit Sensoren
                noch mit Lampen.
              </p>
            </div>
          )}
        </Modal>
      )}
    </>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
