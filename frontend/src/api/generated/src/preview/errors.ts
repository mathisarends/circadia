import {
  forOperation,
  isDeviceNotFoundProblemEmbedded,
  isPreviewNotHeldProblemEmbedded,
} from "../problems.ts";
import type { DeviceNotFoundProblemEmbedded } from "../models.ts";
import type { PreviewNotHeldProblemEmbedded } from "./models.ts";

export type HoldProblem = DeviceNotFoundProblemEmbedded;
export const withHoldErrors = forOperation<HoldProblem>(isDeviceNotFoundProblemEmbedded);

export type ShowProblem = DeviceNotFoundProblemEmbedded | PreviewNotHeldProblemEmbedded;
export const withShowErrors = forOperation<ShowProblem>(isDeviceNotFoundProblemEmbedded, isPreviewNotHeldProblemEmbedded);
