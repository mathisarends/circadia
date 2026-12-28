import { Resource } from "../context.ts";
import type { HttpOptions } from "../transport/http.ts";
import { path } from "../transport/url.ts";
import type { LampId, RoomId, SensorId } from "../models.ts";
import type {
  DayScenarioSchema,
  DayStepSchema,
  LampSwitchSchema,
} from "./models.ts";
import {
  withLeaveRoomErrors,
  withReportMotionErrors,
  withSimulateDayErrors,
  withSwitchLampErrors,
} from "./errors.ts";

export class SimulationClient extends Resource {
  /**
   * Empty a room at once
   *
   * HTTP POST /api/v1/simulation/rooms/{room_id}/leave
   */
  readonly leaveRoom = withLeaveRoomErrors((
    input: { roomId: RoomId },
    options?: HttpOptions,
  ): Promise<void> => {
    return Resource.context(this).http.post(
      path`/api/v1/simulation/rooms/${input.roomId}/leave`,
      {
        ...options,
        operation: "simulation.leave_room",
        responses: { "204": [] },
      },
    );
  });

  /**
   * Walk past a sensor
   *
   * HTTP POST /api/v1/simulation/sensors/{sensor_id}/motion
   */
  readonly reportMotion = withReportMotionErrors((
    input: { sensorId: SensorId },
    options?: HttpOptions,
  ): Promise<void> => {
    return Resource.context(this).http.post(
      path`/api/v1/simulation/sensors/${input.sensorId}/motion`,
      {
        ...options,
        operation: "simulation.report_motion",
        responses: { "204": [] },
      },
    );
  });

  /**
   * Preview lighting and heating for one day without controlling devices
   *
   * HTTP POST /api/v1/simulation/day
   */
  readonly simulateDay = withSimulateDayErrors((
    input: { body: DayScenarioSchema },
    options?: HttpOptions,
  ): Promise<DayStepSchema[]> => {
    return Resource.context(this).http.post("/api/v1/simulation/day", {
      ...options,
      operation: "simulation.simulate_day",
      responses: { "200": ["application/json"] },
      body: input.body,
    });
  });

  /**
   * Switch a lamp as the Hue app would
   *
   * HTTP PUT /api/v1/simulation/lamps/{lamp_id}
   */
  readonly switchLamp = withSwitchLampErrors((
    input: { lampId: LampId; body: LampSwitchSchema },
    options?: HttpOptions,
  ): Promise<void> => {
    return Resource.context(this).http.put(
      path`/api/v1/simulation/lamps/${input.lampId}`,
      {
        ...options,
        operation: "simulation.switch_lamp",
        responses: { "204": [] },
        body: input.body,
      },
    );
  });
}
