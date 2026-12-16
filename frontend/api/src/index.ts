export { createClient, type Client } from "./client.js";
export type { ClientOptions, RpcConnectOptions } from "./context.js";
export type {
  ClientAuth,
  AuthContext,
  AuthCredentials,
} from "./runtime/auth.js";
export type * from "./models.js";
export { HttpError, type HttpOptions } from "./runtime/http.js";
export {
  ProblemError,
  ProtocolError,
  problemFrom,
  type Problem,
} from "./runtime/problem.js";
export { RpcClientError } from "./runtime/rpc/index.js";
export const problemCodes = {
  eventNotFound: "event_not_found",
  floorplanRejected: "floorplan_rejected",
  historyUnavailable: "history_unavailable",
  internalServerError: "internal_server_error",
  invalidHistoryRange: "invalid_history_range",
  modeNotFound: "mode_not_found",
  requestNotDelivered: "request_not_delivered",
  requestValidationError: "request_validation_error",
  roomNotFound: "room_not_found",
  sceneNotFound: "scene_not_found",
} as const;
