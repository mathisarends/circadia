export type Change = LampChanged | SensorChanged | RoomChanged | FloorplanChanged | FloorplanRemoved;
export type EventNotFoundProblem = {
  code: "event_not_found";
  detail?: string;
  instance?: string;
  status: 404;
  title: string;
  type: "urn:fastapi-canon:problem/event_not_found";
  [key: string]: unknown;
};
export type EventNotFoundProblemEmbedded = globalThis.Pick<EventNotFoundProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type EventPage = {
  events: HistoryEvent[];
  next_after_id: number | null;
};
export type Fixture = "ceiling" | "floor" | "table";
export type FloorplanChanged = {
  room: FloorplanRoom;
  seq: number;
  type: "floorplan";
};
export type FloorplanRejectedProblem = {
  code: "floorplan_rejected";
  detail?: string;
  instance?: string;
  /** Which room or device does not fit, in plain words. */
  reason: string;
  status: 422;
  title: string;
  type: "urn:fastapi-canon:problem/floorplan_rejected";
  [key: string]: unknown;
};
export type FloorplanRejectedProblemEmbedded = globalThis.Pick<FloorplanRejectedProblem, "code" | "detail" | "instance" | "reason" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type FloorplanRemoveRoomParams = {
  room: string;
};
export type FloorplanRemoved = {
  room: string;
  seq: number;
  type: "floorplan_removed";
};
export type FloorplanReplaceParams = {
  rooms: FloorplanRoom[];
};
export type FloorplanRoom = {
  corridor?: boolean;
  devices?: PlacedDevice[];
  /** Added by hand, without lamps or sensors. */
  extra?: boolean;
  id: Name;
  name: string;
  outline: Point[];
};
export type Health = {
  status?: "ok";
};
export type HistoricalLamp = {
  /** Percent, from 0 to 100. */
  brightness?: number | null;
  /** #rrggbb, null in white. */
  color?: string | null;
  /** White temperature, null in color. */
  kelvin?: number | null;
  observed_at?: string | null;
  on?: boolean | null;
  reachable?: boolean;
};
export type HistoricalRoom = {
  lamps: { [key: string]: HistoricalLamp };
  sensors: { [key: string]: SensorStatus };
  status: RoomStatus | null;
};
export type HistoryEvent = {
  action?: string | null;
  active?: boolean | null;
  at: string;
  correlation_id: string | null;
  echo?: boolean | null;
  id: number;
  kind: string;
  lamp?: string | null;
  lux?: number | null;
  on?: boolean | null;
  online?: boolean | null;
  reason?: string | null;
  room: string;
  scene?: string | null;
  sensor?: string | null;
  trigger?: string | null;
};
export type HistoryEventsParams = {
  after_id?: Id | null;
  end: string;
  limit?: number;
  room?: string | null;
  start: string;
};
export type HistoryExplainParams = {
  event_id: Id;
};
export type HistorySnapshot = {
  last_gap: string | null;
  rooms: { [key: string]: HistoricalRoom };
};
export type HistorySnapshotParams = {
  at: string;
  room?: string | null;
};
export type HistoryStatisticsParams = {
  end: string;
  room?: string | null;
  start: string;
  within_seconds?: number;
};
export type HistoryUnavailableProblem = {
  code: "history_unavailable";
  detail?: string;
  instance?: string;
  status: 503;
  title: string;
  type: "urn:fastapi-canon:problem/history_unavailable";
  [key: string]: unknown;
};
export type HistoryUnavailableProblemEmbedded = globalThis.Pick<HistoryUnavailableProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type HomeChangedNotification = {
  jsonrpc: "2.0";
  method: "home.changed";
  params: Change;
};
export type InternalServerProblem = {
  code: "internal_server_error";
  detail?: string;
  instance?: string;
  status: 500;
  title: string;
  type: "urn:fastapi-canon:problem/internal_server_error";
  [key: string]: unknown;
};
export type InvalidHistoryRangeProblem = {
  code: "invalid_history_range";
  detail?: string;
  instance?: string;
  status: 422;
  title: string;
  type: "urn:fastapi-canon:problem/invalid_history_range";
  [key: string]: unknown;
};
export type InvalidHistoryRangeProblemEmbedded = globalThis.Pick<InvalidHistoryRangeProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type LampChanged = {
  lamp: string;
  room: string;
  seq: number;
  status: LampStatus;
  type: "lamp";
};
export type LampPreview = {
  /** Percent, from 0 to 100. */
  brightness: number;
  /** #rrggbb, null in white. */
  color: string | null;
  /** White temperature, null in color. */
  kelvin: number | null;
  /** The lamp's name in circadia.yaml. */
  name: string;
  scene: string;
};
export type LampStatus = {
  /** Percent, from 0 to 100. */
  brightness?: number | null;
  /** #rrggbb, null in white. */
  color?: string | null;
  /** White temperature, null in color. */
  kelvin?: number | null;
  on?: boolean | null;
  reachable?: boolean;
};
export type LampView = {
  id: string;
  status: LampStatus;
};
export type ModeNotFoundProblem = {
  code: "mode_not_found";
  detail?: string;
  instance?: string;
  status: 404;
  title: string;
  type: "urn:fastapi-canon:problem/mode_not_found";
  [key: string]: unknown;
};
export type ModeNotFoundProblemEmbedded = globalThis.Pick<ModeNotFoundProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type Name = string;
export type Number = number;
export type PlacedDevice = PlacedLamp | PlacedSensor;
export type PlacedLamp = {
  facing?: Number;
  fixture?: Fixture;
  id: Name;
  kind: "lamp";
  x: Number;
  y: Number;
  z: Number;
};
export type PlacedSensor = {
  facing?: Number;
  id: Name;
  kind: "sensor";
  x: Number;
  y: Number;
  z: Number;
};
export type Point = {
  x: Number;
  y: Number;
};
export type PreviewSimulateParams = {
  /** Today when null. */
  day?: string | null;
  lux: number;
  minute: number;
  occupied: boolean;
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
export type RequestNotDeliveredProblem = {
  code: "request_not_delivered";
  detail?: string;
  instance?: string;
  status: 503;
  title: string;
  type: "urn:fastapi-canon:problem/request_not_delivered";
  [key: string]: unknown;
};
export type RequestNotDeliveredProblemEmbedded = globalThis.Pick<RequestNotDeliveredProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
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
  type: "urn:fastapi-canon:problem/request_validation_error";
  [key: string]: unknown;
};
export type RoomChanged = {
  room: string;
  seq: number;
  status: RoomStatus;
  type: "room";
};
export type RoomNotFoundProblem = {
  code: "room_not_found";
  detail?: string;
  instance?: string;
  status: 404;
  title: string;
  type: "urn:fastapi-canon:problem/room_not_found";
  [key: string]: unknown;
};
export type RoomNotFoundProblemEmbedded = globalThis.Pick<RoomNotFoundProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type RoomPreview = {
  /** The name people read. */
  label: string;
  lamps: LampPreview[];
  reason: string;
  room: string;
  /** What a visit would get. Null keeps the lamps off. */
  scene: string | null;
  /** Each scene of the day by its start time. */
  schedule: { [key: string]: string };
  /** The scene that the schedule names for this moment. */
  target: string;
  /** Below this light level the lamps come on. */
  threshold_lux: number | null;
};
export type RoomStatus = {
  /** Sensors that noticed someone during this visit. */
  active_sensors?: string[];
  automatic_scenes_paused_until?: string | null;
  light_on?: boolean | null;
  /** The latest light level in the room. */
  lux?: number | null;
  /** Someone chose the light by hand. */
  manual_override?: boolean;
  mode?: string | null;
  /** The next start in the schedule that brings another scene. */
  next_change?: ScheduledChange | null;
  /** When the engine published. */
  observed_at?: string | null;
  /** Null while the sensors are unsure. */
  occupied?: boolean | null;
  /** When the light goes out, unless someone moves before. */
  off_at?: string | null;
  /** Why the light is as it is, such as dark or manual. */
  reason: string;
  /** The scene the lamps last received. */
  scene?: string | null;
  unreachable_lamps?: string[];
};
export type RoomView = {
  id: string;
  lamps: LampView[];
  modes: string[];
  name: string;
  scenes: string[];
  sensors: SensorView[];
  /** Null until the engine has published it. */
  status: RoomStatus | null;
};
export type RoomsApplySceneParams = {
  correlation_id?: Correlation;
  room: string;
  scene: string;
};
export type RoomsPauseParams = {
  correlation_id?: Correlation;
  room: string;
};
export type RoomsResumeParams = {
  correlation_id?: Correlation;
  room: string;
};
export type RoomsSetModeParams = {
  correlation_id?: Correlation;
  mode: string | null;
  room: string;
};
export type RoomsTurnOffParams = {
  correlation_id?: Correlation;
  room: string;
};
export type SceneNotFoundProblem = {
  code: "scene_not_found";
  detail?: string;
  instance?: string;
  status: 404;
  title: string;
  type: "urn:fastapi-canon:problem/scene_not_found";
  [key: string]: unknown;
};
export type SceneNotFoundProblemEmbedded = globalThis.Pick<SceneNotFoundProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};
export type ScheduledChange = {
  at: string;
  scene: string;
};
export type SensorChanged = {
  room: string;
  sensor: string;
  seq: number;
  status: SensorStatus;
  type: "sensor";
};
export type SensorStatus = {
  /** Motion or presence right now. */
  active?: boolean | null;
  battery?: number | null;
  lux?: number | null;
  online?: boolean | null;
  reported_at?: string | null;
};
export type SensorView = {
  detects: "motion" | "presence" | "daylight";
  id: string;
  status: SensorStatus;
};
export type Simulation = {
  day: string;
  phase: string | null;
  rooms: RoomPreview[];
  timezone: string;
};
export type Snapshot = {
  floorplan: FloorplanRoom[];
  rooms: RoomView[];
  seq: number;
};
export type WeeklyStatistics = {
  /** Automatic shutoffs followed by fresh activity within the window. */
  false_shutoffs: number;
  manual_corrections: number;
  room: string;
  shutoffs: number;
  /** ISO week in the home's time zone, for example 2026-W50. */
  week: string;
};
export type Correlation = string | null;
export type Id = number;
