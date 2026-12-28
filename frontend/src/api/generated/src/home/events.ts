import type { LightSchema } from "../events.ts";
import type { LampId, RoomId, SensorId } from "../models.ts";

export type DoorSchema = {
  horizontal: boolean;
  id: string;
  width: number;
  x: number;
  z: number;
};

export type HeatingStepSchema = {
  away: number;
  home: number;
  minute: number;
};

export type HomeChangedEvent = {
  home: HomeSchema;
  type: "home";
};

export type HomeEventSchema = SnapshotEvent | HomeChangedEvent | LampChangedEvent | SensorChangedEvent;

export type HomeSchema = {
  /** Live room measurements and airing advice, independent of playback */
  climate?: { [key: string]: RoomClimateSchema };
  doors: DoorSchema[];
  /** Today's scheduled room targets in Celsius at home and while away */
  heating?: { [key: string]: HeatingStepSchema[] };
  phases: PhaseSchema[];
  rooms: RoomSchema[];
  /** Found, but not placed yet */
  spare: (LampSchema | SensorSchema)[];
  /** Minutes after midnight today, or null when the home has no location */
  sun: SunTimesSchema | null;
  /** Hue rooms without a floor plan */
  waitingRooms: WaitingRoomSchema[];
};

export type LampChangedEvent = {
  lamp: LampStateSchema;
  type: "lamp";
};

export type LampKind = "ceiling" | "table" | "floor";

export type LampLightSchema = {
  brightness: number;
  color?: string | null;
  warmth: number;
};

export type LampSchema = {
  id: LampId;
  kind: LampKind;
  name: string;
  /** The room of the lamp in Hue */
  roomId: RoomId;
  x: number;
  z: number;
};

export type LampStateSchema = {
  id: LampId;
  isOn: boolean;
  light: LightSchema;
};

export type PhaseSchema = {
  /** Minutes */
  fade: number;
  id: string;
  name: string;
  /** Minutes after midnight */
  start: number;
  sun?: SunEvent | null;
};

export type Point = [number, number];

export type RoomClimateSchema = {
  advice: string;
  humidity: number | null;
  temperature: number | null;
};

export type RoomLightSchema = {
  absolute?: boolean;
  adaptive?: boolean;
  brightness: number;
  dynamic?: boolean;
  hueBase?: string | null;
  lamps?: { [key: string]: LampLightSchema };
  warmth: number;
};

export type RoomSchema = {
  applied: { [key: string]: RoomLightSchema };
  canAdapt?: boolean;
  depth: number;
  holdSeconds: number;
  hueScenes?: { [key: string]: string };
  id: RoomId;
  lamps: LampSchema[];
  name: string;
  sensors: SensorSchema[];
  shape: Point[] | null;
  type: RoomType;
  viewAngle: ViewAngle;
  wantsDoor: boolean;
  width: number;
  x: number;
  z: number;
};

export type RoomType = "buero" | "flur" | "schlafen" | "wohnen";

export type SensorChangedEvent = {
  sensor: SensorStateSchema;
  type: "sensor";
};

export type SensorSchema = {
  atDoor?: boolean;
  id: SensorId;
  name: string;
  nx: number;
  nz: number;
  roomId: RoomId | null;
  x: number;
  y: number;
  z: number;
};

export type SensorStateSchema = {
  battery: number;
  id: SensorId;
  isActive: boolean;
};

export type SnapshotEvent = {
  home: HomeSchema;
  lamps: LampStateSchema[];
  /** Minutes after midnight at the home */
  minute: number;
  sensors: SensorStateSchema[];
  type: "snapshot";
};

export type SunEvent = "rise" | "set";

export type SunTimesSchema = {
  rise: number;
  set: number;
};

export type ViewAngle = [number, number];

export type WaitingRoomSchema = {
  applied: { [key: string]: RoomLightSchema };
  canAdapt?: boolean;
  holdSeconds: number;
  hueScenes?: { [key: string]: string };
  id: RoomId;
  name: string;
};
