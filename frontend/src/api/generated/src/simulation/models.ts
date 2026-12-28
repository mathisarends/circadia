import type { RoomId } from "../models.ts";

export type DayEvent = {
  at: string;
  kind: "leave" | "return" | "visit" | "clear" | "turn";
  lux?: Lux | null;
  room?: Name | null;
  temperature?: Temperature | null;
};

export type DayScenarioSchema = {
  day?: string | null;
  events?: DayEvent[];
};

export type DayStepSchema = {
  at: string;
  away: boolean | null;
  heatingReason: string | null;
  lightingReason: string | null;
  phase: string | null;
  room: RoomId;
  scene: string | null;
  scheduledScene: string | null;
  temperature: number | null;
};

export type LampSwitchSchema = {
  isOn: boolean;
};

export type Lux = number;

export type Name = string;

export type Temperature = number;
