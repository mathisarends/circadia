import { Resource } from "../context.js";
import { operations } from "../problems.js";
import type * as M from "../models.js";
import type { HttpOptions } from "../runtime/http.js";
import { path } from "../runtime/url.js";

export class SimulationApi extends Resource {
  /**
   * Empty a room at once
   *
   * HTTP POST /api/v1/simulation/rooms/{room_id}/leave
   */
  readonly leaveRoom = Object.assign((
    input: { roomId: M.RoomId },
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
  }, { problemFrom: operations.SimulationLeaveRoomProblem });

  /**
   * Walk past a sensor
   *
   * HTTP POST /api/v1/simulation/sensors/{sensor_id}/motion
   */
  readonly reportMotion = Object.assign((
    input: { sensorId: M.SensorId },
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
  }, { problemFrom: operations.SimulationReportMotionProblem });

  /**
   * Preview lighting and heating for one day without controlling devices
   *
   * HTTP POST /api/v1/simulation/day
   */
  readonly simulateDay = Object.assign((
    input: { body: M.DayScenarioSchema },
    options?: HttpOptions,
  ): Promise<M.DayStepSchema[]> => {
    return Resource.context(this).http.post("/api/v1/simulation/day", {
      ...options,
      operation: "simulation.simulate_day",
      responses: { "200": ["application/json"] },
      body: input.body,
    });
  }, { problemFrom: operations.SimulationSimulateDayProblem });

  /**
   * Switch a lamp as the Hue app would
   *
   * HTTP PUT /api/v1/simulation/lamps/{lamp_id}
   */
  readonly switchLamp = Object.assign((
    input: { lampId: M.LampId; body: M.LampSwitchSchema },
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
  }, { problemFrom: operations.SimulationSwitchLampProblem });
}
