import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { RpcRequestOptions } from "../runtime/rpc/core.js";

export class PreviewApi extends Resource {
  /**
   * Simulate every room at one minute of a day, at one light level.
   *
   * RPC preview.simulate
   */
  simulate(
    params: M.PreviewSimulateParams,
    options?: RpcRequestOptions,
  ): Promise<M.Simulation> {
    return this.rpc().then((c) => c.preview.simulate(params, options));
  }
}
