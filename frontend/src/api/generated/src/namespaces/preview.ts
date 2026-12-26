import { Resource } from "../context.js";
import type * as M from "../models.js";
import type {
  WebSocketRequestOptions,
  WebSocketStream,
} from "../runtime/websocket/core.js";

export class PreviewApi extends Resource {
  /**
   * Keep the lamps of a room for this screen until the stream ends.
   *
   * WebSocket preview.hold
   */
  hold(
    params: M.PreviewHoldParams,
    options?: {
      readonly signal?: AbortSignal;
      readonly onReopen?: () => void | Promise<void>;
    },
  ): Promise<WebSocketStream<M.PreviewHeldEvent>> {
    return Resource.context(this).websocket().then(
      (c) => c.preview.hold(params, options),
    );
  }

  /**
   * Show light on lamps of a held room.
   *
   * WebSocket preview.show
   */
  show(
    params: M.PreviewShowParams,
    options?: WebSocketRequestOptions,
  ): Promise<void> {
    return Resource.context(this).websocket().then(
      (c) => c.preview.show(params, options),
    );
  }
}
