import { Resource } from "../context.js";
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
  change(
    params: M.HomeChangeSchema = {},
    options?: WebSocketRequestOptions,
  ): Promise<M.HomeSchema> {
    return this.websocket().then((c) => c.home.change(params, options));
  }

  /**
   * Get
   *
   * HTTP GET /api/v1/home
   */
  get(options?: HttpOptions): Promise<M.HomeSchema> {
    return this.http.get("/api/v1/home", options);
  }

  /**
   * Send the whole home first, then every change.
   *
   * WebSocket home.watch
   */
  watch(
    options?: {
      readonly signal?: AbortSignal;
      readonly onReopen?: () => void | Promise<void>;
    },
  ): Promise<WebSocketStream<M.HomeEventSchema>> {
    return this.websocket().then((c) => c.home.watch(options));
  }
}
