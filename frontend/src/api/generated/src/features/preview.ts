import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { RpcRequestOptions, RpcStream } from "../runtime/rpc/core.js";

export class PreviewApi extends Resource {
  /**
   * Keep the lamps of a room for this screen until the stream ends.
   *
   * RPC preview.hold
   */
  hold(
    params: M.PreviewHoldParams,
    options?: { readonly signal?: AbortSignal },
  ): Promise<RpcStream<M.PreviewHeldEvent>> {
    return this.rpc().then((c) => c.preview.hold(params, options));
  }

  /**
   * Show light on lamps of a held room.
   *
   * RPC preview.show
   */
  show(
    params: M.PreviewShowParams,
    options?: RpcRequestOptions,
  ): Promise<void> {
    return this.rpc().then((c) => c.preview.show(params, options));
  }
}
