import { Resource } from "../context.ts";
import type { PreviewHeldEvent } from "./events.ts";
import type { PreviewHoldParams, PreviewShowParams } from "./models.ts";
import { withHoldErrors, withShowErrors } from "./errors.ts";
import type {
  WebSocketRequestOptions,
  WebSocketStream,
} from "../transport/websocket/core.ts";

export class PreviewClient extends Resource {
  /**
   * Keep the lamps of a room for this screen until the stream ends.
   *
   * WebSocket preview.hold
   */
  readonly hold = withHoldErrors((
    params: PreviewHoldParams,
    options?: {
      readonly signal?: AbortSignal;
      readonly onReopen?: () => void | Promise<void>;
    },
  ): Promise<WebSocketStream<PreviewHeldEvent>> => {
    return Resource.context(this).websocket().then(
      (c) => c.preview.hold(params, options),
    );
  });

  /**
   * Show light on lamps of a held room.
   *
   * WebSocket preview.show
   */
  readonly show = withShowErrors((
    params: PreviewShowParams,
    options?: WebSocketRequestOptions,
  ): Promise<void> => {
    return Resource.context(this).websocket().then(
      (c) => c.preview.show(params, options),
    );
  });
}
