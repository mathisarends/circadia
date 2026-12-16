import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import {
  Box,
  Crosshair,
  Footprints,
  Info,
  LampCeiling,
  LampDesk,
  LampFloor,
  Plus,
  Radar,
  RotateCcw,
  Square,
  Trash,
  TriangleExclamationPoint,
  X,
} from "lucide-react";
import { home } from "./home";
import {
  FIELD,
  FIXTURE_HEIGHT,
  analyse,
  angleTo,
  area,
  doors,
  extraRoom,
  label,
  moveRoom,
  placeDevice,
  reshape,
  suggest,
  tidy,
  type Analysis,
  type Device,
  type Fixture,
  type Handle,
  type PlanRoom,
  type Point,
} from "./plan";
import { Scene, deviceKind, type Mode, type Selection } from "./Scene";
import "./floorplan.css";

const STORE = `circadia.floorplan.v2:${home.map((room) => [room.id, ...room.lamps, ...room.sensors.map((s) => s.id)].join(",")).join("|")}`;
const EXTRA_NAMES = ["Wohnzimmer", "Küche", "Bad", "Abstellraum", "Balkon"];
const NONE: Selection = { room: null, device: null };

const isPoint = (p: unknown): p is Point => typeof p === "object" && p !== null && typeof (p as Point).x === "number" && typeof (p as Point).y === "number";

function load(): PlanRoom[] {
  try {
    const saved = JSON.parse(localStorage.getItem(STORE) ?? "null") as PlanRoom[] | null;
    if (Array.isArray(saved) && saved.every((room) => Array.isArray(room.outline) && room.outline.every(isPoint) && Array.isArray(room.devices))) {
      return saved;
    }
  } catch {
    // A broken entry falls back to a fresh suggestion.
  }
  return suggest(home);
}

/** The value as it was when `frozen` turned true, and the current value otherwise. */
function useFrozen<T>(value: T, frozen: boolean): T {
  const [kept, setKept] = useState(value);
  if (!frozen && kept !== value) setKept(value);
  return frozen ? kept : value;
}

function App() {
  const [rooms, setRooms] = useState(load);
  const [selection, setSelection] = useState<Selection>(NONE);
  const [mode, setMode] = useState<Mode>("3d");
  const [view, setView] = useState(0);
  // While something is dragged, the plan changes on every frame. The slow work
  // waits for the end of the drag and uses the plan as it was before it.
  const [dragging, setDragging] = useState(false);
  const settled = useFrozen(rooms, dragging);

  useEffect(() => localStorage.setItem(STORE, JSON.stringify(settled)), [settled]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setSelection(NONE);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const openings = useMemo(() => doors(rooms), [rooms]);
  const settledOpenings = useMemo(() => doors(settled), [settled]);
  const analyses = useMemo(
    () =>
      Object.fromEntries(
        rooms.map((room) => {
          // Finding the best spot for a sensor takes too long for every frame of a drag,
          // and moving a neighbour changes the doors it looks for. So a room without a
          // sensor keeps its suggestion until the drag ends.
          const before = settled.find((other) => other.id === room.id);
          const waits = dragging && before && !room.devices.some((device) => device.kind === "sensor");
          return [room.id, waits ? analyse(before, settled, settledOpenings) : analyse(room, rooms, openings)];
        }),
      ) as Record<string, Analysis>,
    [rooms, openings, settled, settledOpenings, dragging],
  );
  const ghosts = useMemo(
    () =>
      Object.fromEntries(
        rooms.map((room) => {
          // A suggestion from before the drag would stand in the wrong place in a room that changed shape.
          const reshaped = settled.find((other) => other.id === room.id)?.outline !== room.outline;
          return [room.id, reshaped ? undefined : analyses[room.id].ghost?.sensor];
        }),
      ) as Record<string, Device | undefined>,
    [rooms, settled, analyses],
  );

  /** Applies an edit to one room. */
  const edit = useCallback((id: string, change: (room: PlanRoom, all: PlanRoom[]) => PlanRoom) => {
    setRooms((all) => {
      let changed = false;
      const next = all.map((room) => {
        if (room.id !== id) return room;
        const edited = change(room, all);
        changed = edited !== room;
        return edited;
      });
      return changed ? next : all;
    });
  }, []);

  const editDevice = useCallback(
    (roomId: string, deviceId: string, change: (device: Device, room: PlanRoom) => Partial<Device>) =>
      edit(roomId, (room) => ({
        ...room,
        devices: room.devices.map((device) => (device.id === deviceId ? { ...device, ...change(device, room) } : device)),
      })),
    [edit],
  );

  const handlers = useMemo(
    () => ({
      onMoveRoom: (id: string, x: number, y: number) => edit(id, (room, all) => moveRoom(all, room, x, y)),
      onReshape: (start: PlanRoom, handle: Handle) => {
        const shape = reshape(start, handle);
        return {
          // Where the shape would break, the room keeps its last good shape.
          move: (p: Point) => edit(start.id, (room, all) => shape(p, all) ?? room),
          end: () => edit(start.id, tidy),
        };
      },
      onMoveDevice: (roomId: string, deviceId: string, p: Point) => editDevice(roomId, deviceId, (_, room) => placeDevice(room, p)),
      onTurnDevice: (roomId: string, deviceId: string, p: Point) =>
        editDevice(roomId, deviceId, (device) => ({ facing: (Math.round(angleTo(device, p) / 5) * 5) % 360 })),
    }),
    [edit, editDevice],
  );

  const restart = () => {
    setRooms(suggest(home));
    setSelection(NONE);
    setView((v) => v + 1);
  };

  const addRoom = (name: string) => {
    const room = extraRoom(name, rooms);
    setRooms((all) => [...all, room]);
    setSelection({ room: room.id, device: null });
    setView((v) => v + 1);
  };

  const removeRoom = (id: string) => {
    setRooms((all) => all.filter((room) => room.id !== id));
    setSelection(NONE);
  };

  const selectedRoom = rooms.find((room) => room.id === selection.room) ?? null;
  const selectedDevice = selectedRoom?.devices.find((device) => device.id === selection.device) ?? null;

  return (
    <main className="fp">
      <Scene
        rooms={rooms}
        openings={openings}
        ghosts={ghosts}
        selection={selection}
        mode={mode}
        view={view}
        onSelect={setSelection}
        onDrag={setDragging}
        {...handlers}
      />

      <header className="fp-title">
        <h1>Grundriss</h1>
        <p>Vorschlag aus Hue · zieh Räume und Geräte ungefähr an ihren Platz</p>
      </header>

      <Toolbar mode={mode} rooms={rooms} onMode={setMode} onFit={() => setView((v) => v + 1)} onAdd={addRoom} onRestart={restart} />

      {selectedRoom && selectedDevice ? (
        <DeviceCard
          key={`${selectedRoom.id}/${selectedDevice.id}`}
          room={selectedRoom}
          device={selectedDevice}
          analysis={analyses[selectedRoom.id]}
          onClose={() => setSelection(NONE)}
          onChange={(change) => editDevice(selectedRoom.id, selectedDevice.id, () => change)}
        />
      ) : selectedRoom ? (
        <RoomCard
          key={selectedRoom.id}
          room={selectedRoom}
          analysis={analyses[selectedRoom.id]}
          onClose={() => setSelection(NONE)}
          onRemove={() => removeRoom(selectedRoom.id)}
        />
      ) : null}

      <footer className="fp-foot">
        <p className="fp-help">
          {selectedDevice
            ? selectedDevice.kind === "sensor"
              ? "Ziehen verschiebt den Sensor, der violette Griff dreht sein Sichtfeld."
              : "Ziehen verschiebt die Lampe."
            : selectedRoom
              ? "Wände lassen sich auch durch den Raum auf die andere Seite ziehen. Eine Ecke nach innen ziehen schneidet sie aus. Der Boden verschiebt den Raum."
              : mode === "3d"
                ? "Wände und Ecken direkt ziehen, der Boden verschiebt den Raum. Freie Fläche dreht die Ansicht."
                : "Wände und Ecken direkt ziehen, der Boden verschiebt den Raum. Freie Fläche verschiebt den Plan."}
        </p>
        <ul className="fp-legend" aria-label="Legende">
          <li>
            <i className="motion" /> Bewegung
          </li>
          <li>
            <i className="presence" /> Präsenz
          </li>
          <li>
            <i className="lamp" /> Licht
          </li>
          <li>
            <i className="ghost" /> Vorschlag
          </li>
        </ul>
      </footer>
    </main>
  );
}

function Toolbar({
  mode,
  rooms,
  onMode,
  onFit,
  onAdd,
  onRestart,
}: {
  mode: Mode;
  rooms: PlanRoom[];
  onMode: (mode: Mode) => void;
  onFit: () => void;
  onAdd: (name: string) => void;
  onRestart: () => void;
}) {
  const [open, setOpen] = useState<"add" | "reset" | null>(null);
  const names = EXTRA_NAMES.filter((name) => !rooms.some((room) => room.name === name));
  const toggle = (menu: "add" | "reset") => setOpen((current) => (current === menu ? null : menu));
  return (
    <nav className="fp-toolbar" aria-label="Ansicht">
      <div className="fp-segment" role="group" aria-label="Ansicht">
        <button className={mode === "2d" ? "active" : ""} onClick={() => onMode("2d")} aria-pressed={mode === "2d"}>
          <Square size={14} /> 2D
        </button>
        <button className={mode === "3d" ? "active" : ""} onClick={() => onMode("3d")} aria-pressed={mode === "3d"}>
          <Box size={14} /> 3D
        </button>
      </div>
      <button className="fp-icon-button" onClick={onFit} title="Grundriss einpassen" aria-label="Grundriss einpassen">
        <Crosshair size={16} />
      </button>
      {names.length > 0 && (
        <div className="fp-menu">
          <button className="fp-icon-button" onClick={() => toggle("add")} title="Raum hinzufügen" aria-label="Raum hinzufügen" aria-expanded={open === "add"}>
            <Plus size={17} />
          </button>
          {open === "add" && (
            <div className="fp-popover">
              <small>Raum ohne Geräte</small>
              {names.map((name) => (
                <button key={name} onClick={() => (setOpen(null), onAdd(name))}>
                  {name}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
      <div className="fp-menu">
        <button className="fp-icon-button" onClick={() => toggle("reset")} title="Neu vorschlagen" aria-label="Neu vorschlagen" aria-expanded={open === "reset"}>
          <RotateCcw size={16} />
        </button>
        {open === "reset" && (
          <div className="fp-popover">
            <small>Alle Änderungen verwerfen und neu vorschlagen?</small>
            <button className="danger" onClick={() => (setOpen(null), onRestart())}>
              Verwerfen
            </button>
            <button onClick={() => setOpen(null)}>Abbrechen</button>
          </div>
        )}
      </div>
    </nav>
  );
}

function DeviceIcon({ device, size = 18 }: { device: Device; size?: number }) {
  if (device.kind === "sensor") return device.detects === "presence" ? <Radar size={size} /> : <Footprints size={size} />;
  return device.fixture === "floor" ? <LampFloor size={size} /> : device.fixture === "table" ? <LampDesk size={size} /> : <LampCeiling size={size} />;
}

const FIXTURES: [Fixture, string][] = [
  ["ceiling", "Decke"],
  ["floor", "Stehlampe"],
  ["table", "Tisch"],
];
const directions = ["oben", "oben rechts", "rechts", "unten rechts", "unten", "unten links", "links", "oben links"];
const metres = (value: number) => value.toFixed(1).replace(".", ",");

function Card({ icon, title, subtitle, tone, onClose, children }: {
  icon: ReactNode;
  title: string;
  subtitle: string;
  tone: string;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <section className="fp-card" aria-label={title}>
      <header>
        <span className={`fp-card-icon ${tone}`}>{icon}</span>
        <div>
          <h2>{title}</h2>
          <p>{subtitle}</p>
        </div>
        <button className="fp-icon-button ghost" onClick={onClose} aria-label="Schließen">
          <X size={16} />
        </button>
      </header>
      {children}
    </section>
  );
}

function Hints({ analysis }: { analysis: Analysis }) {
  if (!analysis.hints.length) return null;
  return (
    <ul className="fp-hints">
      {analysis.hints.map((hint, i) => (
        <li key={i} className={hint.tone}>
          {hint.tone === "warn" ? <TriangleExclamationPoint size={14} /> : <Info size={14} />}
          <span>{hint.text}</span>
        </li>
      ))}
    </ul>
  );
}

function Meter({ share }: { share: number }) {
  return (
    <div className="fp-meter">
      <span>Raum im Blick</span>
      <div>
        <i style={{ width: `${Math.round(share * 100)}%` }} />
      </div>
      <b>{Math.round(share * 100)} %</b>
    </div>
  );
}

function DeviceCard({
  room,
  device,
  analysis,
  onClose,
  onChange,
}: {
  room: PlanRoom;
  device: Device;
  analysis: Analysis;
  onClose: () => void;
  onChange: (change: Partial<Device>) => void;
}) {
  const sensor = device.kind === "sensor";
  const field = sensor ? FIELD[device.detects ?? "motion"] : null;
  return (
    <Card
      icon={<DeviceIcon device={device} />}
      title={label(device.id)}
      subtitle={`${deviceKind(device)} · ${room.name}`}
      tone={sensor ? (device.detects ?? "motion") : "lamp"}
      onClose={onClose}
    >
      {!sensor && (
        <div className="fp-choice" role="group" aria-label="Art der Leuchte">
          {FIXTURES.map(([fixture, name]) => (
            <button
              key={fixture}
              className={(device.fixture ?? "ceiling") === fixture ? "active" : ""}
              aria-pressed={(device.fixture ?? "ceiling") === fixture}
              onClick={() => onChange({ fixture, z: FIXTURE_HEIGHT[fixture] })}
            >
              <DeviceIcon device={{ ...device, fixture }} size={16} />
              {name}
            </button>
          ))}
        </div>
      )}
      {field && (
        <>
          {analysis.share !== null && <Meter share={analysis.share} />}
          <label className="fp-slider">
            <span>
              Blickrichtung <b>nach {directions[Math.round(device.facing / 45) % 8]}</b>
            </span>
            <input
              type="range"
              min={0}
              max={355}
              step={5}
              value={(Math.round(device.facing / 5) * 5) % 360}
              onChange={(e) => onChange({ facing: Number(e.target.value) })}
            />
          </label>
        </>
      )}
      <label className="fp-slider">
        <span>
          Höhe <b>{metres(device.z)} m</b>
        </span>
        <input type="range" min={0.2} max={2.5} step={0.1} value={device.z} onChange={(e) => onChange({ z: Number(e.target.value) })} />
      </label>
      {field && (
        <p className="fp-note">
          Sichtfeld etwa {field.angle}° und {field.range} m. Wände verdecken die Sicht.
        </p>
      )}
      {sensor && <Hints analysis={{ ...analysis, hints: analysis.hints.filter((hint) => hint.tone === "warn") }} />}
    </Card>
  );
}

function RoomCard({
  room,
  analysis,
  onClose,
  onRemove,
}: {
  room: PlanRoom;
  analysis: Analysis;
  onClose: () => void;
  onRemove: () => void;
}) {
  const lamps = room.devices.filter((device) => device.kind === "lamp").length;
  const sensors = room.devices.length - lamps;
  return (
    <Card
      icon={<Square size={16} />}
      title={room.name}
      subtitle={`${metres(area(room.outline))} m²${room.extra ? " · ohne Geräte" : ` · ${lamps} ${lamps === 1 ? "Lampe" : "Lampen"}, ${sensors} ${sensors === 1 ? "Sensor" : "Sensoren"}`}`}
      tone="room"
      onClose={onClose}
    >
      {analysis.share !== null && <Meter share={analysis.share} />}
      <Hints analysis={analysis} />
      {room.extra && (
        <button className="fp-button quiet" onClick={onRemove}>
          <Trash size={14} /> Raum entfernen
        </button>
      )}
    </Card>
  );
}

// No StrictMode: the scene's labels live outside the canvas and are positioned every frame.
createRoot(document.getElementById("root")!).render(<App />);
