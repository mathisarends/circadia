export { createClient, type Client } from "./client.js";
export type {
  ClientOptions,
  WebSocketOptions,
  WebSocketAdapter,
  WebSocketConnectOptions,
} from "./context.js";
export type {
  ClientAuth,
  AuthContext,
  AuthCredentials,
} from "./runtime/auth.js";
export * from "./models.js";
export { problemFrom } from "./problems.js";
export type {
  ProblemByCode,
  HealthGetProblem,
  HomeChangeProblem,
  HomeGetProblem,
  HomeWatchProblem,
  PreviewHoldProblem,
  PreviewShowProblem,
  SimulationLeaveRoomProblem,
  SimulationReportMotionProblem,
  SimulationSimulateDayProblem,
  SimulationSwitchLampProblem,
  TimelineEventsProblem,
  TimelinePeopleProblem,
  TimelinePeriodsProblem,
  TimelineRecognizeProblem,
  TimelineReportsProblem,
  TimelineRequestProblem,
  TimelineStateProblem,
  TimelineStaysProblem,
} from "./problems.js";
export {
  ApiError,
  ProblemError,
  ProtocolError,
  TransportError,
  type Problem,
  type ValidationIssue,
} from "./runtime/problem.js";
export type { HttpOptions } from "./runtime/http.js";
export {
  HttpError,
  HttpTimeoutError,
  isHttpError,
} from "./runtime/http-errors.js";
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
} from "./runtime/websocket/index.js";
export {
  WebSocketError,
  WebSocketConnectError,
  WebSocketConnectionLostError,
  WebSocketRemoteError,
  WebSocketRequestTimeoutError,
  WebSocketResponseValidationError,
  WebSocketTransportError,
  HomeRejectedError as WebSocketHomeRejectedError,
  DeviceNotFoundError as WebSocketDeviceNotFoundError,
  PreviewNotHeldError as WebSocketPreviewNotHeldError,
} from "./runtime/websocket/index.js";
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
