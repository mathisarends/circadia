import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { RpcRequestOptions } from "../runtime/rpc/core.js";

export class FloorplanApi extends Resource {
  /**
   * Add a room or replace the one with its id. The last change of a room wins.
   *
   * RPC floorplan.put_room
   */
  putRoom(
    params: M.FloorplanRoom,
    options?: RpcRequestOptions,
  ): Promise<M.FloorplanRoom> {
    return this.rpc().then((c) => c.floorplan.putRoom(params, options));
  }

  /**
   * Remove a room. An unknown room changes nothing.
   *
   * RPC floorplan.remove_room
   */
  removeRoom(
    params: M.FloorplanRemoveRoomParams,
    options?: RpcRequestOptions,
  ): Promise<void> {
    return this.rpc().then((c) => c.floorplan.removeRoom(params, options));
  }

  /**
   * Start over with these rooms, for instance from a new suggestion.
   *
   * RPC floorplan.replace
   */
  replace(
    params: M.FloorplanReplaceParams,
    options?: RpcRequestOptions,
  ): Promise<M.FloorplanRoom[]> {
    return this.rpc().then((c) => c.floorplan.replace(params, options));
  }
}
