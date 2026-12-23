import { Resource } from "../context.js";
import type * as M from "../models.js";
import { path, type HttpOptions } from "../runtime/http.js";

export class SimulationApi extends Resource {
  /**
   * Empty a room at once
   *
   * HTTP POST /api/v1/simulation/rooms/{room_id}/leave
   */
  leaveRoom(input: { room_id: string }, options?: HttpOptions): Promise<void> {
    return this.http.post(
      path`/api/v1/simulation/rooms/${input.room_id}/leave`,
      options,
    );
  }

  /**
   * Walk past a sensor
   *
   * HTTP POST /api/v1/simulation/sensors/{sensor_id}/motion
   */
  reportMotion(
    input: { sensor_id: string },
    options?: HttpOptions,
  ): Promise<void> {
    return this.http.post(
      path`/api/v1/simulation/sensors/${input.sensor_id}/motion`,
      options,
    );
  }

  /**
   * Switch a lamp as the Hue app would
   *
   * HTTP PUT /api/v1/simulation/lamps/{lamp_id}
   */
  switchLamp(
    input: { lamp_id: string; body: M.LampSwitchSchema },
    options?: HttpOptions,
  ): Promise<void> {
    return this.http.put(path`/api/v1/simulation/lamps/${input.lamp_id}`, {
      ...options,
      body: input.body,
    });
  }
}
