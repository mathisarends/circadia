export { createClient, type Client } from "./client.ts";
export type {
  ClientOptions,
  WebSocketOptions,
  WebSocketAdapter,
  WebSocketConnectOptions,
} from "./context.ts";
export type {
  ClientAuth,
  AuthContext,
  AuthCredentials,
} from "./transport/auth.ts";
export { problemFrom } from "./problems.ts";
export type { ProblemByCode } from "./problems.ts";
export {
  ApiError,
  ProblemError,
  ProtocolError,
  TransportError,
  type Problem,
  type ValidationIssue,
} from "./transport/problem.ts";
export type { HttpOptions } from "./transport/http.ts";
export {
  HttpError,
  HttpTimeoutError,
  isHttpError,
} from "./transport/http-errors.ts";
export type {
  ClientTransport,
  WebSocketClientCall,
  WebSocketClientCallOutcome,
  WebSocketClientMiddleware,
  WebSocketConnectionState,
  WebSocketStreamInfo,
  WebSocketStreamOverflowHandler,
  ConnectionName,
  Endpoint,
  WebSocketRequestOptions,
} from "./transport/websocket/index.ts";
export {
  WebSocketError,
  WebSocketConnectError,
  WebSocketConnectionLostError,
  WebSocketRemoteError,
  WebSocketRequestTimeoutError,
  WebSocketResponseValidationError,
  WebSocketTransportError,
} from "./transport/websocket/index.ts";
export const problemCodes = {
  deviceNotFound: "device_not_found",
  forbiddenOrigin: "forbidden_origin",
  homeRejected: "home_rejected",
  intentRejected: "intent_rejected",
  internalError: "internal_error",
  observationRejected: "observation_rejected",
  previewNotHeld: "preview_not_held",
  timelineForbidden: "timeline_forbidden",
  timelineUnauthenticated: "timeline_unauthenticated",
  timelineUnavailable: "timeline_unavailable",
  validationError: "validation_error",
} as const;
export { LampId, RoomId, SensorId } from "./models.ts";
export type {
  DeviceNotFoundProblem,
  DeviceNotFoundProblemEmbedded,
  ForbiddenOriginProblem,
  HomeRejectedProblem,
  HomeRejectedProblemEmbedded,
  HttpProblem,
  InternalServerProblem,
  RequestValidationProblem,
} from "./models.ts";
export type { LightSchema } from "./events.ts";
export {
  DeviceNotFoundError as WebSocketDeviceNotFoundError,
  HomeRejectedError as WebSocketHomeRejectedError,
} from "./transport/websocket/index.ts";
export * as health from "./health/index.ts";
export * as home from "./home/index.ts";
export * as preview from "./preview/index.ts";
export * as simulation from "./simulation/index.ts";
export * as timeline from "./timeline/index.ts";
