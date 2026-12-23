import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { HttpOptions } from "../runtime/http.js";
import type { RpcRequestOptions, RpcStream } from "../runtime/rpc/core.js";

export class HomeApi extends Resource {
  /**
   * Save the changed parts and return the home as it is now.
   *
   * RPC home.change
   */
  change(
    params: M.HomeChangeSchema = {},
    options?: RpcRequestOptions,
  ): Promise<M.HomeSchema> {
    return this.rpc().then((c) => c.home.change(params, options));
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
   * RPC home.watch
   */
  watch(
    options?: { readonly signal?: AbortSignal },
  ): Promise<RpcStream<M.SnapshotEvent | M.HomeChangedEvent | M.LampChangedEvent | M.SensorChangedEvent>> {
    return this.rpc().then((c) => c.home.watch(options));
  }
}
