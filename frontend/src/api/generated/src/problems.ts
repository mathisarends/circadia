import type * as M from "./models.js";
import { problemFrom as carriedProblem, type Problem } from "./runtime/problem.js";

/** The declared problem types of each code. */
export interface ProblemByCode {
  device_not_found: M.DeviceNotFoundProblem | M.DeviceNotFoundProblemEmbedded;
  forbidden_origin: M.ForbiddenOriginProblem;
  home_rejected: M.HomeRejectedProblem | M.HomeRejectedProblemEmbedded;
  intent_rejected: M.IntentRejectedProblem;
  internal_error: M.InternalServerProblem;
  observation_rejected: M.ObservationRejectedProblem;
  preview_not_held: M.PreviewNotHeldProblem | M.PreviewNotHeldProblemEmbedded;
  timeline_forbidden: M.TimelineForbiddenProblem;
  timeline_unauthenticated: M.TimelineUnauthenticatedProblem;
  timeline_unavailable: M.TimelineUnavailableProblem;
  validation_error: M.RequestValidationProblem;
}

/** Keeps undeclared codes distinct, so that comparing with a declared one narrows. */
declare enum UndeclaredCode {
  Code = "",
}

type AnyProblem =
  | ProblemByCode[keyof ProblemByCode]
  | (Problem & { code: UndeclaredCode });

/** Return the Problem an error carries, or `null` for unrelated failures.
 * Pass a declared `code` to receive only that problem with its extensions.
 */
export function problemFrom(error: unknown): AnyProblem | null;
export function problemFrom<Code extends keyof ProblemByCode>(
  error: unknown,
  code: Code,
): ProblemByCode[Code] | null;
export function problemFrom(error: unknown, code?: string): Problem | null {
  const problem = carriedProblem(error);
  return code === undefined || problem?.code === code ? problem : null;
}
