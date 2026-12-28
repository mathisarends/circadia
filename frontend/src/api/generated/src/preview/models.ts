import type { LightSchema } from "../events.ts";
import type { RoomId } from "../models.ts";

export type PreviewHoldParams = {
  roomId: RoomId;
};

export type PreviewNotHeldProblem = {
  code: "preview_not_held";
  detail?: string;
  instance?: string;
  status: 409;
  title: string;
  type: "https://github.com/mathisarends/circadia/problems/preview_not_held";
  [key: string]: unknown;
};

export type PreviewNotHeldProblemEmbedded = globalThis.Pick<PreviewNotHeldProblem, "code" | "detail" | "instance" | "title" | "type"> & {status?: never; [key: string]: unknown};

export type PreviewShowParams = {
  lights: { [key: string]: LightSchema };
  roomId: RoomId;
};
