export type Action = "scene" | "off" | "mode" | "set_override" | "clear_override" | "context";
export type Activity = {
  active: boolean;
  detector: "motion" | "presence";
  holdSeconds?: number;
  kind: "sensor.activity";
};
export type Availability = {
  kind: "sensor.availability";
  online: boolean;
};
export type Boundary = "started" | "stopped" | "gap" | "reconfigured";
export type Climate = {
  humidity: number | null;
  kind: "climate.measured";
  temperature: number | null;
};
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
export type Doubt = "low_confidence" | "conflicting_signals";
export type Ending = "cleared" | "expired" | "interrupted" | "changed";
export type Entry = {
  event: Observation;
  recordedAt: string;
  sequence: number;
};
export type Evidence = "phone" | "voice" | "inferred";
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
export type Heating = {
  kind: "heating.target";
  reason: string;
  temperature: number;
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
export type Household = {
  cursor: number;
  people: PersonStatus[];
  status: Status;
  updatedAt: string | null;
};
export type Intent = {
  action: string;
  kind: "intent.received";
};
export type IntentRejectedProblem = {
  code: "intent_rejected";
  detail?: string;
  instance?: string;
  status: 422;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/intent_rejected";
  [key: string]: unknown;
};
export type IntentSchema = {
  action: Action;
  correlationId?: string | null;
  mode?: string | null;
  scene?: string | null;
  source?: string | null;
  state?: string | null;
};
export type InternalServerProblem = {
  code: "internal_error";
  detail?: string;
  instance?: string;
  status: 500;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/internal_error";
  [key: string]: unknown;
};
export type Kind = "recording" | "sensor.activity" | "sensor.availability" | "light.changed" | "lighting.changed" | "climate.measured" | "heating.target" | "thermostat.reported" | "intent.received" | "person.presence" | "speaker.recognized";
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
export type LampStatus = {
  brightness: number | null;
  device: string;
  mirek: number | null;
  on: boolean | null;
  origin: Origin;
  sequence: number;
};
export type LampSwitchSchema = {
  isOn: boolean;
};
export type Light = {
  brightness?: number | null;
  kind: "light.changed";
  mirek?: number | null;
  on?: boolean | null;
  origin: Origin;
  properties?: string[];
  scene?: string | null;
  snapshot?: boolean;
};
export type LightSchema = {
  brightness: number;
  warmth: number;
};
export type Lighting = {
  kind: "lighting.changed";
  manual: boolean;
  mode: string | null;
  on: boolean | null;
  scene: string | null;
  simulated: boolean;
};
export type Lux = number;
export type Metric = "room.visit" | "light.on" | "lighting.override";
export type Name = string;
export type Observation = {
  correlationId?: string | null;
  device?: string | null;
  id?: string;
  occurredAt: string;
  payload: Payload;
  room?: string | null;
  source: string;
  version?: 1;
};
export type ObservationRejectedProblem = {
  code: "observation_rejected";
  detail?: string;
  instance?: string;
  status: 422;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/observation_rejected";
  [key: string]: unknown;
};
export type Origin = "automatic" | "requested" | "manual" | "unknown";
export type Page = {
  cursor: number;
  discardedThrough: number;
  events: Entry[];
  hasMore: boolean;
};
export type Payload = Recording | Activity | Availability | Light | Lighting | Climate | Heating | Thermostat | Intent | PersonPresence | Recognition;
export type Period = {
  device: string | null;
  durationSeconds: number;
  endSequence: number | null;
  endedAt: string | null;
  ending: Ending | null;
  estimated: boolean;
  metric: Metric;
  room: string | null;
  startSequence: number;
  startedAt: string;
};
export type PersonPresence = {
  home: boolean | null;
  inferRoom?: boolean;
  kind: "person.presence";
  person: string;
};
export type PersonStatus = {
  confidence: number | null;
  doubt: Doubt | null;
  evidence: Evidence | null;
  home: boolean | null;
  homeChangedAt: string | null;
  observedAt: string;
  person: string;
  room: string | null;
  roomSince: string | null;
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
export type Place = "person.home" | "person.visit";
export type Point = [number, number];
export type PreviewHeldEvent = {
  roomId: RoomId;
};
export type PreviewHoldParams = {
  roomId: RoomId;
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
  roomId: RoomId;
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
export type ReceiptSchema = {
  correlationId: string;
};
export type Recognition = {
  confidence: number;
  kind: "speaker.recognized";
  person: string;
};
export type Recording = {
  kind: "recording";
  lost?: number;
  state: Boundary;
};
export type RequestValidationProblem = {
  code: "validation_error";
  detail?: string;
  instance?: string;
  issues: ({
    code: string;
    message: string;
    path: (string | number)[];
  })[];
  status: 422;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/validation_error";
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
export type RoomStatus = {
  climate: Climate | null;
  estimated: boolean;
  heating: Heating | null;
  lamps: LampStatus[];
  lastMotion: string | null;
  lighting: Lighting | null;
  observedAt: string;
  occupied: boolean | null;
  occupiedSince: string | null;
  room: string;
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
export type Snapshot = {
  cursor: number;
  rooms: RoomStatus[];
  status: Status;
  updatedAt: string | null;
};
export type SnapshotEvent = {
  home: HomeSchema;
  lamps: LampStateSchema[];
  /** Minutes after midnight at the home */
  minute: number;
  sensors: SensorStateSchema[];
  type: "snapshot";
};
export type SpeakerReport = {
  confidence: number;
  id: string;
  occurredAt: string;
  person: string;
  room: string;
};
export type Status = "live" | "stale" | "stopped" | "offline";
export type Stay = {
  confidence: number | null;
  durationSeconds: number;
  endSequence: number | null;
  endedAt: string | null;
  ending: Ending | null;
  evidence: Evidence;
  metric: Place;
  person: string;
  room: string | null;
  startSequence: number;
  startedAt: string;
};
export type SunEvent = "rise" | "set";
export type SunTimesSchema = {
  rise: number;
  set: number;
};
export type Temperature = number;
export type Thermostat = {
  kind: "thermostat.reported";
  measured: number | null;
  setpoint: number | null;
  switchedOff: boolean | null;
};
export type TimelineForbiddenProblem = {
  code: "timeline_forbidden";
  detail?: string;
  instance?: string;
  status: 403;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/timeline_forbidden";
  [key: string]: unknown;
};
export type TimelineUnauthenticatedProblem = {
  code: "timeline_unauthenticated";
  detail?: string;
  instance?: string;
  status: 401;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/timeline_unauthenticated";
  [key: string]: unknown;
};
export type TimelineUnavailableProblem = {
  code: "timeline_unavailable";
  detail?: string;
  instance?: string;
  status: 503;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/timeline_unavailable";
  [key: string]: unknown;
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
function parseString(value: unknown, name: string): string {
  if (typeof value !== "string" || !value.trim()) {
    throw new globalThis.TypeError(`Invalid ${name}`);
  }
  return value;
}

declare const brand: unique symbol;

export type LampId = string & {
  readonly [brand]: "LampId";
};
export const LampId = {
  parse(value: unknown): LampId {
    return parseString(value, "LampId") as LampId;
  },
};

export type RoomId = string & {
  readonly [brand]: "RoomId";
};
export const RoomId = {
  parse(value: unknown): RoomId {
    return parseString(value, "RoomId") as RoomId;
  },
};

export type SensorId = string & {
  readonly [brand]: "SensorId";
};
export const SensorId = {
  parse(value: unknown): SensorId {
    return parseString(value, "SensorId") as SensorId;
  },
};
