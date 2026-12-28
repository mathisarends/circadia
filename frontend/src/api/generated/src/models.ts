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

export type ForbiddenOriginProblem = {
  code: "forbidden_origin";
  detail?: string;
  instance?: string;
  status: 403;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/forbidden_origin";
  [key: string]: unknown;
};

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

export type HttpProblem = {
  code: string;
  detail?: string;
  instance?: string;
  status: number;
  title: string;
  type: string;
  [key: string]: unknown;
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
