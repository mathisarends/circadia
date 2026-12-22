const lightOf = (brightness, warmth) => ({ brightness, warmth });

const SAMPLE_PHASES = [
  { id: "morgen", name: "Morgen", start: 390, fade: 45 },
  { id: "tag", name: "Tag", start: 540, fade: 60 },
  { id: "abend", name: "Abend", start: 1110, fade: 75 },
  { id: "nacht", name: "Nacht", start: 1350, fade: 30 },
];

const SAMPLE_ROOMS = [
  {
    id: "arbeitszimmer",
    name: "Arbeitszimmer",
    type: "buero",
    x: 0,
    z: 5,
    width: 3.1,
    depth: 3.6,
    viewAngle: [0.3, 0.72],
    holdSeconds: 900,
    lamps: [
      { id: "a1", name: "Deckenlampe", kind: "ceiling", x: 1.55, z: 6.8 },
      { id: "a2", name: "Schreibtisch", kind: "table", x: 0.6, z: 8 },
      { id: "a3", name: "Leselampe", kind: "floor", x: 0.45, z: 5.6 },
    ],
    sensors: [{ id: "s1", name: "Präsenzsensor", x: 2.98, y: 1.45, z: 5.3, nx: -1, nz: 0, battery: 91 }],
    applied: {
      morgen: lightOf(50, 48),
      tag: lightOf(92, 12),
      abend: lightOf(45, 60),
      nacht: lightOf(10, 87),
    },
    present: true,
  },
  {
    id: "flur",
    name: "Flur",
    type: "flur",
    x: 0,
    z: 3.6,
    width: 5.3,
    depth: 1.4,
    viewAngle: [1.12, 0.78],
    holdSeconds: 90,
    lamps: [
      { id: "f1", name: "Hinten", kind: "ceiling", x: 1.32, z: 4.3 },
      { id: "f2", name: "Vorn", kind: "ceiling", x: 3.98, z: 4.3 },
    ],
    sensors: [
      { id: "s2", name: "Türsensor", atDoor: true, x: 5.1, y: 1.45, z: 3.72, nx: 0, nz: 1, battery: 12 },
      { id: "s3", name: "Flursensor", x: 0.12, y: 1.45, z: 4.3, nx: 1, nz: 0, battery: 84 },
    ],
    applied: {
      morgen: lightOf(35, 63),
      tag: lightOf(85, 20),
      abend: lightOf(34, 72),
      nacht: lightOf(10, 87),
    },
  },
  {
    id: "schlafzimmer",
    name: "Schlafzimmer",
    type: "schlafen",
    x: 0,
    z: 0,
    width: 3.9,
    depth: 3.6,
    viewAngle: [0.82, 0.72],
    holdSeconds: 300,
    lamps: [
      { id: "b1", name: "Deckenlampe", kind: "ceiling", x: 1.95, z: 1.8 },
      { id: "b2", name: "Links", kind: "table", x: 0.5, z: 2.5 },
      { id: "b3", name: "Rechts", kind: "table", x: 2.7, z: 0.45 },
      { id: "b4", name: "Kommode", kind: "table", x: 3.45, z: 2.4 },
    ],
    sensors: [],
    applied: { morgen: lightOf(40, 62), tag: lightOf(65, 36), abend: lightOf(28, 82), nacht: lightOf(5, 95) },
  },
];

const SAMPLE_DOORS = [
  { id: "haustuer", x: 5.3, z: 4.3, horizontal: false, width: 0.9 },
  { id: "tuer-arbeitszimmer", x: 1.55, z: 5, horizontal: true, width: 0.9 },
  { id: "tuer-schlafzimmer", x: 1.95, z: 3.6, horizontal: true, width: 0.9 },
];

const SAMPLE_SPARE = [
  { id: "n1", name: "Stehlampe", kind: "floor" },
  { id: "n2", name: "Neuer Sensor", battery: 100 },
];
