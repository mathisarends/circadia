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

export type Doubt = "low_confidence" | "conflicting_signals";

export type Ending = "cleared" | "expired" | "interrupted" | "changed";

export type Entry = {
  event: Observation;
  recordedAt: string;
  sequence: number;
};

export type Evidence = "phone" | "voice" | "inferred";

export type Heating = {
  kind: "heating.target";
  reason: string;
  temperature: number;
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

export type Kind = "recording" | "sensor.activity" | "sensor.availability" | "light.changed" | "lighting.changed" | "climate.measured" | "heating.target" | "thermostat.reported" | "intent.received" | "person.presence" | "speaker.recognized";

export type LampStatus = {
  brightness: number | null;
  device: string;
  mirek: number | null;
  on: boolean | null;
  origin: Origin;
  sequence: number;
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

export type Lighting = {
  kind: "lighting.changed";
  manual: boolean;
  mode: string | null;
  on: boolean | null;
  scene: string | null;
  simulated: boolean;
};

export type Metric = "room.visit" | "light.on" | "lighting.override";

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

export type Place = "person.home" | "person.visit";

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

export type Snapshot = {
  cursor: number;
  rooms: RoomStatus[];
  status: Status;
  updatedAt: string | null;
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
