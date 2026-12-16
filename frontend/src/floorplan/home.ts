import type { RecognizedRoom } from "./plan";

// Stand-in for the Hue and Zigbee2MQTT import: a made-up home with an office, an
// L-shaped hall and a bedroom. The page will read the real rooms from the API later.
export const home: RecognizedRoom[] = [
  {
    id: "arbeitszimmer",
    name: "Arbeitszimmer",
    lamps: ["decke", "schreibtisch", "leselampe"],
    sensors: [{ id: "praesenz", detects: "presence" }],
  },
  {
    id: "flur",
    name: "Flur",
    lamps: ["decke_vorne", "decke_hinten"],
    sensors: [
      { id: "tuer", detects: "motion" },
      { id: "bewegung", detects: "motion" },
    ],
  },
  {
    id: "schlafzimmer",
    name: "Schlafzimmer",
    lamps: ["decke", "nachttisch_links", "nachttisch_rechts", "kommode"],
    sensors: [],
  },
];
