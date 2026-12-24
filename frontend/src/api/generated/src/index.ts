export { createClient, type Client } from "./client.js";
export type { ClientOptions, WebSocketConnectOptions } from "./context.js";
export type {
  ClientAuth,
  AuthContext,
  AuthCredentials,
} from "./runtime/auth.js";
export type * from "./models.js";
export { HttpError, type HttpOptions } from "./runtime/http.js";
export { problemFrom, type ProblemByCode } from "./problems.js";
export {
  ClientError,
  ProblemError,
  ProtocolError,
  TransportError,
  type Problem,
} from "./runtime/problem.js";
export {
  WebSocketClientError,
  WebSocketConnectError,
  WebSocketRemoteError,
} from "./runtime/websocket/index.js";
export const problemCodes = {
  deviceNotFound: "device_not_found",
  forbiddenOrigin: "forbidden_origin",
  homeRejected: "home_rejected",
  internalServerError: "internal_server_error",
  previewNotHeld: "preview_not_held",
  requestValidationError: "request_validation_error",
} as const;
