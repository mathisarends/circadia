import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { RpcClient } from "../runtime/rpc/client.js";
import { observe } from "../runtime/observe.js";
import type { RpcRequestOptions } from "../runtime/rpc/core.js";

export class HomeApi extends Resource {
  /**
   * Send every change with the next number. After a gap, read a new snapshot.
   *
   * RPC home.changed
   */
  changed(
    options?: { signal?: AbortSignal },
  ): ReturnType<RpcClient["home"]["changed"]> {
    return observe(
      () => this.rpc().then((c) => c.home.changed()),
      this.signal(options?.signal),
    );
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
