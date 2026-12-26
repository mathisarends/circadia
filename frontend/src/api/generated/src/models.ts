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
  room: string;
  scene: string | null;
  scheduledScene: string | null;
  temperature: number | null;
};
export type DeviceNotFoundProblem = {
  code: "device_not_found";
  detail?: string;
  instance?: string;
  status: 404;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/device_not_found";
  [key: string]: unknown;
};
export type DeviceNotFoundProblemEmbedded = globalThis.Pick<DeviceNotFoundProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type DoorSchema = {
  horizontal: boolean;
  id: string;
  width: number;
  x: number;
  z: number;
};
export type ForbiddenOriginProblem = {
  code: "forbidden_origin";
  detail?: string;
  instance?: string;
  status: 403;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/forbidden_origin";
  [key: string]: unknown;
};
export type HealthResponse = {
  status?: "ok";
};
export type HeatingStepSchema = {
  away: number;
  home: number;
  minute: number;
};
export type HomeChangeSchema = {
  doors?: DoorSchema[] | null;
  phases?: PhaseSchema[] | null;
  /** Changed rooms. Null takes a room off the floor plan. */
  rooms?: { [key: string]: RoomSchema | null };
};
export type HomeChangedEvent = {
  home: HomeSchema;
  type: "home";
};
export type HomeEventSchema = SnapshotEvent | HomeChangedEvent | LampChangedEvent | SensorChangedEvent;
export type HomeRejectedProblem = {
  code: "home_rejected";
  detail?: string;
  instance?: string;
  reason: string;
  status: 422;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/home_rejected";
  [key: string]: unknown;
};
export type HomeRejectedProblemEmbedded = globalThis.Pick<HomeRejectedProblem, "code" | "detail" | "instance" | "reason" | "title" | "type"> & {status?: never; [key: string]: unknown};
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
export type InternalServerProblem = {
  code: "internal_server_error";
  detail?: string;
  instance?: string;
  status: 500;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/internal_server_error";
  [key: string]: unknown;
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
  id: string;
  kind: LampKind;
  name: string;
  /** The room of the lamp in Hue */
  roomId: string;
  x: number;
  z: number;
};
export type LampStateSchema = {
  id: string;
  isOn: boolean;
  light: LightSchema;
};
export type LampSwitchSchema = {
  isOn: boolean;
};
export type LightSchema = {
  brightness: number;
  warmth: number;
};
export type Lux = number;
export type Name = string;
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
export type PreviewHeldEvent = {
  roomId: string;
};
export type PreviewHoldParams = {
  room_id: string;
};
export type PreviewNotHeldProblem = {
  code: "preview_not_held";
  detail?: string;
  instance?: string;
  status: 409;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/preview_not_held";
  [key: string]: unknown;
};
export type PreviewNotHeldProblemEmbedded = globalThis.Pick<PreviewNotHeldProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type PreviewShowParams = {
  lights: { [key: string]: LightSchema };
  room_id: string;
};
export type HttpProblem = {
  code: string;
  detail?: string;
  instance?: string;
  status: number;
  title: string;
  type: string;
  [key: string]: unknown;
};
export type RequestValidationProblem = {
  code: "request_validation_error";
  detail?: string;
  errors: ({
    code: string;
    detail: string;
    in?: "path" | "query" | "header" | "cookie";
    parameter?: string;
    pointer?: string;
  })[];
  instance?: string;
  status: 422;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/request_validation_error";
  [key: string]: unknown;
};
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
  id: string;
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
  id: string;
  name: string;
  nx: number;
  nz: number;
  roomId: string | null;
  x: number;
  y: number;
  z: number;
};
export type SensorStateSchema = {
  battery: number;
  id: string;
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
export type Temperature = number;
export type ViewAngle = [number, number];
export type WaitingRoomSchema = {
  applied: { [key: string]: RoomLightSchema };
  canAdapt?: boolean;
  holdSeconds: number;
  hueScenes?: { [key: string]: string };
  id: string;
  name: string;
};
