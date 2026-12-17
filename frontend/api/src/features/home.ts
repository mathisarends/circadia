import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { RpcRequestOptions, RpcStream } from "../runtime/rpc/core.js";

export class HomeApi extends Resource {
  /**
   * Send every change with the next number. After a gap, read a new snapshot.
   *
   * RPC home.changed
   */
  changed(
    options?: { readonly signal?: AbortSignal },
  ): Promise<RpcStream<M.LampChanged | M.SensorChanged | M.RoomChanged | M.FloorplanChanged | M.FloorplanRemoved>> {
    return this.rpc().then((c) => c.home.changed(options));
  }

  /**
   * Read the whole home, numbered like the changes.
   *
   * RPC home.snapshot
   */
  snapshot(options?: RpcRequestOptions): Promise<M.Snapshot> {
    return this.rpc().then((c) => c.home.snapshot(options));
  }
}
