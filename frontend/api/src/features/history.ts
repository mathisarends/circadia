import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { RpcRequestOptions } from "../runtime/rpc/core.js";

export class HistoryApi extends Resource {
  /**
   * Page through the timeline in a half-open time interval.
   *
   * RPC history.events
   */
  events(
    params: M.HistoryEventsParams,
    options?: RpcRequestOptions,
  ): Promise<M.EventPage> {
    return this.rpc().then((c) => c.history.events(params, options));
  }

  /**
   * Follow one request or input through the engine and Hue.
   *
   * RPC history.explain
   */
  explain(
    params: M.HistoryExplainParams,
    options?: RpcRequestOptions,
  ): Promise<M.HistoryEvent[]> {
    return this.rpc().then((c) => c.history.explain(params, options));
  }

  /**
   * Last known values at an instant, by room and device name.
   *
   * RPC history.snapshot
   */
  snapshot(
    params: M.HistorySnapshotParams,
    options?: RpcRequestOptions,
  ): Promise<M.HistorySnapshot> {
    return this.rpc().then((c) => c.history.snapshot(params, options));
  }

  /**
   * Count shutoffs, quick returns and manual changes by local ISO week.
   *
   * RPC history.statistics
   */
  statistics(
    params: M.HistoryStatisticsParams,
    options?: RpcRequestOptions,
  ): Promise<M.WeeklyStatistics[]> {
    return this.rpc().then((c) => c.history.statistics(params, options));
  }
}
