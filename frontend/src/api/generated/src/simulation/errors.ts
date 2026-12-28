import {
  forOperation,
  isDeviceNotFoundProblem,
  isHomeRejectedProblem,
} from "../problems.ts";
import type { DeviceNotFoundProblem, HomeRejectedProblem } from "../models.ts";

export type LeaveRoomProblem = DeviceNotFoundProblem;
export const withLeaveRoomErrors = forOperation<LeaveRoomProblem>(isDeviceNotFoundProblem);

export type ReportMotionProblem = DeviceNotFoundProblem;
export const withReportMotionErrors = forOperation<ReportMotionProblem>(isDeviceNotFoundProblem);

export type SimulateDayProblem = DeviceNotFoundProblem | HomeRejectedProblem;
export const withSimulateDayErrors = forOperation<SimulateDayProblem>(isDeviceNotFoundProblem, isHomeRejectedProblem);

export type SwitchLampProblem = DeviceNotFoundProblem;
export const withSwitchLampErrors = forOperation<SwitchLampProblem>(isDeviceNotFoundProblem);
