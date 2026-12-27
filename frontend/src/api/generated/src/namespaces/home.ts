import { Resource } from "../context.js";
import { operations } from "../problems.js";
import type * as M from "../models.js";
import type { HttpOptions } from "../runtime/http.js";
import type {
  WebSocketRequestOptions,
  WebSocketStream,
} from "../runtime/websocket/core.js";

export class HomeApi extends Resource {
  /**
   * Save the changed parts and return the home as it is now.
   *
   * WebSocket home.change
   */
  readonly change = Object.assign((
    params: M.HomeChangeSchema = {},
    options?: WebSocketRequestOptions,
  ): Promise<M.HomeSchema> => {
    return Resource.context(this).websocket().then(
      (c) => c.home.change(params, options),
    );
  }, { problemFrom: operations.HomeChangeProblem });

  /**
   * Return the home as it is now
   *
   * HTTP GET /api/v1/home
   */
  readonly get = Object.assign((
    options?: HttpOptions,
  ): Promise<M.HomeSchema> => {
    return Resource.context(this).http.get("/api/v1/home", {
      ...options,
      operation: "home.get",
      responses: { "200": ["application/json"] },
    });
  }, { problemFrom: operations.HomeGetProblem });

  /**
   * Send the whole home first, then every change.
   *
   * WebSocket home.watch
   */
  readonly watch = Object.assign((
    options?: {
      readonly signal?: AbortSignal;
      readonly onReopen?: () => void | Promise<void>;
    },
  ): Promise<WebSocketStream<M.HomeEventSchema>> => {
    return Resource.context(this).websocket().then(
      (c) => c.home.watch(options),
    );
  }, { problemFrom: operations.HomeWatchProblem });
}
