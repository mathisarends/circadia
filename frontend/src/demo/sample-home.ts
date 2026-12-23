import type { SavedHome } from "../home/home";
import type { Light, LightByPhase } from "../home/types";

const light = (brightness: number, warmth: number): Light => ({ brightness, warmth });

const lights = (morgen: Light, tag: Light, abend: Light, nacht: Light): LightByPhase => ({
  morgen,
  tag,
  abend,
  nacht,
});

export const SAMPLE_HOME: SavedHome = {
  phases: [
    { id: "morgen", name: "Morgen", start: 390, fade: 45 },
    { id: "tag", name: "Tag", start: 540, fade: 60 },
    { id: "abend", name: "Abend", start: 1110, fade: 75 },
    { id: "nacht", name: "Nacht", start: 1350, fade: 30 },
  ],
  rooms: [
    {
      id: "arbeitszimmer",
      name: "Arbeitszimmer",
      type: "buero",
      x: 0,
      z: 5,
      width: 3.1,
      depth: 3.6,
      shape: null,
      viewAngle: [0.3, 0.72],
      holdSeconds: 900,
      lamps: [
        { id: "a1", name: "Deckenlampe", roomId: "arbeitszimmer", kind: "ceiling", x: 1.55, z: 6.8 },
        { id: "a2", name: "Schreibtisch", roomId: "arbeitszimmer", kind: "table", x: 0.6, z: 8 },
        { id: "a3", name: "Leselampe", roomId: "arbeitszimmer", kind: "floor", x: 0.45, z: 5.6 },
      ],
      sensors: [
        {
          id: "s1",
          name: "Präsenzsensor",
          roomId: "arbeitszimmer",
          x: 2.98,
          y: 1.45,
          z: 5.3,
          nx: -1,
          nz: 0,
          battery: 91,
        },
      ],
      applied: lights(light(50, 48), light(92, 12), light(45, 60), light(10, 87)),
      wantsDoor: false,
    },
    {
      id: "flur",
      name: "Flur",
      type: "flur",
      x: 0,
      z: 3.6,
      width: 5.3,
      depth: 1.4,
      shape: null,
      viewAngle: [1.12, 0.78],
      holdSeconds: 90,
      lamps: [
        { id: "f1", name: "Hinten", roomId: "flur", kind: "ceiling", x: 1.32, z: 4.3 },
        { id: "f2", name: "Vorn", roomId: "flur", kind: "ceiling", x: 3.98, z: 4.3 },
      ],
      sensors: [
        {
          id: "s2",
          name: "Türsensor",
          roomId: "flur",
          atDoor: true,
          x: 5.1,
          y: 1.45,
          z: 3.72,
          nx: 0,
          nz: 1,
          battery: 12,
        },
        { id: "s3", name: "Flursensor", roomId: "flur", x: 0.12, y: 1.45, z: 4.3, nx: 1, nz: 0, battery: 84 },
      ],
      applied: lights(light(35, 63), light(85, 20), light(34, 72), light(10, 87)),
      wantsDoor: false,
    },
    {
      id: "schlafzimmer",
      name: "Schlafzimmer",
      type: "schlafen",
      x: 0,
      z: 0,
      width: 3.9,
      depth: 3.6,
      shape: null,
      viewAngle: [0.82, 0.72],
      holdSeconds: 300,
      lamps: [
        { id: "b1", name: "Deckenlampe", roomId: "schlafzimmer", kind: "ceiling", x: 1.95, z: 1.8 },
        { id: "b2", name: "Links", roomId: "schlafzimmer", kind: "table", x: 0.5, z: 2.5 },
        { id: "b3", name: "Rechts", roomId: "schlafzimmer", kind: "table", x: 2.7, z: 0.45 },
        { id: "b4", name: "Kommode", roomId: "schlafzimmer", kind: "table", x: 3.45, z: 2.4 },
      ],
      sensors: [],
      applied: lights(light(40, 62), light(65, 36), light(28, 82), light(5, 95)),
      wantsDoor: false,
    },
  ],
  occupiedRoomId: "arbeitszimmer",
  doors: [
    { id: "haustuer", x: 5.3, z: 4.3, horizontal: false, width: 0.9 },
    { id: "tuer-arbeitszimmer", x: 1.55, z: 5, horizontal: true, width: 0.9 },
    { id: "tuer-schlafzimmer", x: 1.95, z: 3.6, horizontal: true, width: 0.9 },
  ],
  spare: [
    { id: "n1", name: "Stehlampe", roomId: "schlafzimmer", kind: "floor", x: 0, z: 0 },
    { id: "n2", name: "Neuer Sensor", roomId: null, battery: 100, x: 0, y: 0, z: 0, nx: 0, nz: 0 },
  ],
  waitingRooms: [],
};
