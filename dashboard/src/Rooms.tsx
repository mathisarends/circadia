import { useState } from "react";
import {
  BedDouble,
  ChevronRight,
  CookingPot,
  DoorOpen,
  House,
  LayoutGrid,
  Lightbulb,
  List,
  Sofa,
  Sun,
  Thermometer,
} from "lucide-react";
import {
  explanation,
  firstMinute,
  roomIsLit,
  roomTitle,
  title,
  type Lamp,
  type Room,
} from "./scenario";

const art: Record<string, [string, typeof House]> = {
  Wohnzimmer: ["living", Sofa],
  Flur: ["hall", DoorOpen],
  Schlafzimmer: ["bed", BedDouble],
  Küche: ["kitchen", CookingPot],
};

function Picture({ room, plan = false }: { room: Room; plan?: boolean }) {
  const [image, Icon] = art[roomTitle(room)] ?? art[title(room.room)] ?? ["other", House];
  const lamp = !plan && room.lamps.length === 1 ? room.lamps[0] : null;
  const filter =
    lamp && lamp.brightness > 0
      ? "brightness(" +
        (0.5 + Math.sqrt(lamp.brightness / 200)) +
        ") saturate(" +
        Math.min(1, 3300 / (lamp.kelvin ?? 3300)) +
        ")"
      : undefined;
  return (
    <div className={"picture " + image + (plan || roomIsLit(room) ? "" : " off")}>
      <div className="art" style={{ filter }} />
      <span className="room-icon">
        <Icon size={19} />
      </span>
    </div>
  );
}

function Levels({ lamp }: { lamp: Lamp }) {
  return (
    <span className="levels">
      <span>
        <Sun />
        {Math.round(lamp.brightness)} %
      </span>
      {lamp.kelvin && (
        <span>
          <Thermometer />
          {lamp.kelvin} K
        </span>
      )}
      {lamp.color && (
        <span>
          <i style={{ backgroundColor: lamp.color }} />
          {lamp.color}
        </span>
      )}
    </span>
  );
}

function Summary({ room }: { room: Room }) {
  if (room.reason === "daylight") return <span>Genug Tageslicht</span>;
  if (room.reason === "vacant") return <span>Keine Anwesenheit</span>;
  if (!room.lamps.length) return <span>Hue-Szene</span>;
  if (room.lamps.length === 1) return <Levels lamp={room.lamps[0]} />;
  return (
    <span>
      {room.lamps.filter((lamp) => lamp.brightness > 0).length} von {room.lamps.length} Lampen an
    </span>
  );
}

function Scene({ room }: { room: Room }) {
  const active = roomIsLit(room);
  return (
    <span className={"scene" + (active ? " lit" : "")}>
      <i />
      {room.scene ? title(room.scene) : "Aus"}
    </span>
  );
}

export function Rooms({ rooms, open }: { rooms: Room[]; open: (room: Room) => void }) {
  const [list, setList] = useState(false);
  return (
    <section aria-label="Räume">
      <div className="room-heading">
        <h2>Räume</h2>
        <span className="counter">
          {rooms.filter(roomIsLit).length} von {rooms.length} aktiv
        </span>
        <div className="layout">
          <button
            aria-pressed={!list}
            aria-label="Kacheln"
            title="Kacheln"
            onClick={() => setList(false)}
          >
            <LayoutGrid />
          </button>
          <button
            aria-pressed={list}
            aria-label="Liste"
            title="Liste"
            onClick={() => setList(true)}
          >
            <List />
          </button>
        </div>
      </div>
      <div className={"rooms " + (list ? "list" : "grid")}>
        {rooms.map((room) => (
          <button key={room.room} className="room" onClick={() => open(room)}>
            <Picture room={room} />
            <div className="room-data">
              <div className="room-name">
                {roomTitle(room)}
                <ChevronRight />
              </div>
              <Scene room={room} />
              <div className="summary">
                <Summary room={room} />
              </div>
            </div>
          </button>
        ))}
      </div>
    </section>
  );
}

type ScheduleProps = { room: Room; minute: number; seek: (minute: number) => void };

function Schedule({ room, minute, seek }: ScheduleProps) {
  const entries = Object.entries(room.schedule);
  const current = entries.filter(([time]) => firstMinute(time) <= minute).at(-1);
  return (
    <div className="schedule">
      {entries.map(([time, scene]) => {
        const start = firstMinute(time);
        return (
          <button
            key={time}
            onClick={() => seek(start)}
            disabled={start > 1439}
            aria-current={current?.[0] === time ? "time" : undefined}
          >
            <time>{time.endsWith(":00") ? time.slice(0, 5) : time}</time>
            <span>{title(scene)}</span>
            <ChevronRight size={16} />
          </button>
        );
      })}
    </div>
  );
}

export function Plan({ rooms, minute, seek }: Omit<ScheduleProps, "room"> & { rooms: Room[] }) {
  return (
    <>
      <p className="intro">Wähle einen Szenenwechsel, um ihn in allen Räumen zu simulieren.</p>
      <div className="rooms grid">
        {rooms.map((room) => (
          <article key={room.room} className="room">
            <Picture room={room} plan />
            <div className="room-data">
              <h3>{roomTitle(room)}</h3>
              <Schedule room={room} minute={minute} seek={seek} />
            </div>
          </article>
        ))}
      </div>
    </>
  );
}

export function Details({ room, lux, minute, seek }: ScheduleProps & { lux: number }) {
  return (
    <>
      <Picture room={room} />
      <div className="details">
        <h2 id="modal-title">{roomTitle(room)}</h2>
        <Scene room={room} />
        <p>{explanation(room, lux)}</p>
        {room.lamps.map((lamp) => (
          <div className="lamp" key={lamp.name}>
            <Lightbulb size={17} />
            <span>
              {lamp.name.startsWith("#") ? "Lampe " + lamp.name.slice(1) : title(lamp.name)}
              {lamp.scene !== room.scene && " · " + title(lamp.scene)}
            </span>
            {lamp.brightness === 0 ? <span>Aus</span> : <Levels lamp={lamp} />}
          </div>
        ))}
        <h3>Tagesplan</h3>
        <Schedule room={room} minute={minute} seek={seek} />
      </div>
    </>
  );
}
