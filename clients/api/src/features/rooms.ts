import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { RpcRequestOptions } from "../runtime/rpc/core.js";

export class RoomsApi extends Resource {
  /**
   * Apply a scene now as a manual choice, even in daylight.
   *
   * RPC rooms.apply_scene
   */
  applyScene(
    params: M.RoomsApplySceneParams,
    options?: RpcRequestOptions,
  ): Promise<void> {
    return this.rpc().then((c) => c.rooms.applyScene(params, options));
  }

  /**
   * Keep the current scene for the room's pause_for.
   *
   * RPC rooms.pause
   */
  pause(
    params: M.RoomsPauseParams,
    options?: RpcRequestOptions,
  ): Promise<void> {
    return this.rpc().then((c) => c.rooms.pause(params, options));
  }

  /**
   * Resume automatic scene changes early.
   *
   * RPC rooms.resume
   */
  resume(
    params: M.RoomsResumeParams,
    options?: RpcRequestOptions,
  ): Promise<void> {
    return this.rpc().then((c) => c.rooms.resume(params, options));
  }

  /**
   * Select a configured mode, or return to the schedule with null.
   *
   * RPC rooms.set_mode
   */
  setMode(
    params: M.RoomsSetModeParams,
    options?: RpcRequestOptions,
  ): Promise<void> {
    return this.rpc().then((c) => c.rooms.setMode(params, options));
  }

  /**
   * Switch the room off and keep it off for the visit.
   *
   * RPC rooms.turn_off
   */
  turnOff(
    params: M.RoomsTurnOffParams,
    options?: RpcRequestOptions,
  ): Promise<void> {
    return this.rpc().then((c) => c.rooms.turnOff(params, options));
  }
}
