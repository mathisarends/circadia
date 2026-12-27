import type { LampId, RoomId, SensorId } from "../api/generated/src";
import type { SunEvent } from "../core/clock";

export type Point = [x: number, z: number];
export type Outline = Point[];

export interface Rectangle {
  x: number;
  z: number;
  width: number;
  depth: number;
}

export interface Floor extends Rectangle {
  shape: Outline | null;
}

export type LampKind = "ceiling" | "table" | "floor";

export interface Lamp {
  id: LampId;
  name: string;
  roomId: RoomId;
  kind: LampKind;
  x: number;
  z: number;
}

export interface SensorPlace {
  x: number;
  y: number;
  z: number;
  nx: number;
  nz: number;
}

export interface Sensor extends SensorPlace {
  id: SensorId;
  name: string;
  roomId: RoomId | null;
  battery: number | null;
  atDoor?: boolean;
}

export type Device = Lamp | Sensor;

export interface HeatingStep {
  minute: number;
  home: number;
  away: number;
}

export interface Light {
  brightness: number;
  warmth: number;
  color?: string | null;
}

export interface RoomLight extends Light {
  hueBase?: string;
  absolute?: boolean;
  dynamic?: boolean;
  adaptive?: boolean;
  lamps?: Record<string, Light>;
}

export type LightByPhase = Record<string, RoomLight>;

export interface Phase {
  id: string;
  name: string;
  start: number;
  fade: number;
  sun?: SunEvent;
}

export interface Visit {
  time: number;
  secondsLate: number;
}

export type RoomType = "buero" | "flur" | "schlafen" | "wohnen";

export interface Room extends Floor {
  id: RoomId;
  name: string;
  type: RoomType;
  viewAngle: [azimuth: number, elevation: number];
  holdSeconds: number;
  lamps: Lamp[];
  sensors: Sensor[];
  hueScenes?: Record<string, string>;
  canAdapt?: boolean;
  applied: LightByPhase;
  draft: LightByPhase;
  wantsDoor: boolean;
  isLit: boolean;
  lastMotionAt: number;
  visits: Visit[];
}

export interface WaitingRoom {
  hueScenes?: Record<string, string>;
  canAdapt?: boolean;
  id: RoomId;
  name: string;
  holdSeconds: number;
  applied: LightByPhase;
  devices: Device[];
}

export interface DoorPlace {
  x: number;
  z: number;
  horizontal: boolean;
  width: number;
}

export interface Door extends DoorPlace {
  id: string;
}

export interface FloorPlan {
  rooms: Room[];
  doors: Door[];
}

export const isLamp = (device: Device): device is Lamp => "kind" in device;
export const devicesOf = (room: Room): Device[] => [...room.lamps, ...room.sensors];
