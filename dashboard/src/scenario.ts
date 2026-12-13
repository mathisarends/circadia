export type Scenario = {
  minute: number;
  day: string;
  lux: number;
  occupied: boolean;
};

export type Lamp = {
  name: string;
  scene: string;
  brightness: number;
  kelvin: number | null;
  color: string | null;
};

export type Room = {
  room: string;
  label: string;
  scene: string | null;
  reason: string;
  target: string;
  // Null means that the room turns on at any light level.
  threshold_lux: number | null;
  lamps: Lamp[];
  schedule: Record<string, string>;
};

export type Home = {
  timezone: string;
  phase: string | null;
  day: string;
  rooms: Room[];
};

export const initial: Scenario = { minute: 1290, day: "", lux: 15, occupied: true };

export function requestPath({ minute, lux, occupied, day }: Scenario) {
  const params = new URLSearchParams({
    minute: String(minute),
    lux: String(lux),
    occupied: String(occupied),
  });
  if (day) params.set("day", day);
  return "/api/simulation?" + params;
}

export function clock(minute: number) {
  return [Math.floor(minute / 60), minute % 60].map((n) => String(n).padStart(2, "0")).join(":");
}

// A solar transition at e.g. 16:04:17 first applies at 16:05 on the minute slider.
export function firstMinute(time: string) {
  const [h, m, s = 0] = time.split(":").map(Number);
  return h * 60 + m + Math.ceil(s / 60);
}

export function timeOfDay(minute: number, phase?: string | null) {
  if (phase === "morning") return "Morgen";
  if (phase === "day") return "Tag";
  if (phase === "evening") return "Abend";
  if (phase === "night") return "Nacht";
  if (minute < 300 || minute >= 1380) return "Nacht";
  if (minute < 600) return "Morgen";
  if (minute < 1080) return "Tag";
  return "Abend";
}

export function roomIsLit(room: Room) {
  return (
    room.scene !== null && (!room.lamps.length || room.lamps.some((lamp) => lamp.brightness > 0))
  );
}

const labels: Record<string, string> = {
  kueche: "Küche",
  buero: "Büro",
  flur: "Flur",
  hallway: "Flur",
  kitchen: "Küche",
  bedroom: "Schlafzimmer",
  living_room: "Wohnzimmer",
  study: "Arbeitszimmer",
  day: "Tag",
  evening: "Abend",
  night: "Nacht",
  morning: "Morgen",
};

export function title(name: string) {
  return Object.hasOwn(labels, name)
    ? labels[name]
    : name.charAt(0).toUpperCase() + name.slice(1).replace(/[_-]/g, " ");
}

// The name from the configuration, or a readable version of the key if it has none.
export function roomTitle({ room, label }: Pick<Room, "room" | "label">) {
  return label === room ? title(room) : label;
}

export function explanation(room: Room, lux: number) {
  if (room.reason === "vacant") return "Niemand betritt den Raum. Das Licht bleibt aus.";
  if (room.reason === "daylight")
    return (
      "Mit " +
      lux +
      " lx ist es hell genug. Erst unter " +
      room.threshold_lux +
      " lx schaltet Circadia beim Betreten das Licht ein."
    );
  if (room.threshold_lux === null)
    return (
      "Dieser Raum schaltet unabhängig vom Tageslicht ein. Circadia wählt „" +
      title(room.target) +
      "“ nach Zeitplan."
    );
  return (
    "Beim Betreten liegt das Tageslicht mit " +
    lux +
    " lx unter der Schwelle von " +
    room.threshold_lux +
    " lx. Circadia wählt „" +
    title(room.target) +
    "“ nach Zeitplan."
  );
}
