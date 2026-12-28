import type * as M from "./transport/contracts.ts";
import {
  ProblemError,
  problemFrom as carriedProblem,
  type Problem,
} from "./transport/problem.ts";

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

type Carried =
  | ProblemByCode[keyof ProblemByCode]
  | (Problem & { code: UndeclaredCode });

/** Return the Problem an error carries, or `null` for unrelated failures.
 * Pass a declared `code` to receive only that problem with its extensions.
 */
export function problemFrom(error: unknown): Carried | null;
export function problemFrom<Code extends keyof ProblemByCode>(
  error: unknown,
  code: Code,
): ProblemByCode[Code] | null;
export function problemFrom(error: unknown, code?: string): Problem | null {
  const problem = carriedProblem(error);
  if (!problem || (code !== undefined && problem.code !== code)) return null;
  switch (problem.code) {
    case "device_not_found":
      return isDeviceNotFoundProblem(problem) || isDeviceNotFoundProblemEmbedded(problem) ? problem : null;
    case "forbidden_origin":
      return isForbiddenOriginProblem(problem) ? problem : null;
    case "home_rejected":
      return isHomeRejectedProblem(problem) || isHomeRejectedProblemEmbedded(problem) ? problem : null;
    case "intent_rejected":
      return isIntentRejectedProblem(problem) ? problem : null;
    case "internal_error":
      return isInternalServerProblem(problem) ? problem : null;
    case "observation_rejected":
      return isObservationRejectedProblem(problem) ? problem : null;
    case "preview_not_held":
      return isPreviewNotHeldProblem(problem) || isPreviewNotHeldProblemEmbedded(problem) ? problem : null;
    case "timeline_forbidden":
      return isTimelineForbiddenProblem(problem) ? problem : null;
    case "timeline_unauthenticated":
      return isTimelineUnauthenticatedProblem(problem) ? problem : null;
    case "timeline_unavailable":
      return isTimelineUnavailableProblem(problem) ? problem : null;
    case "validation_error":
      return isRequestValidationProblem(problem) ? problem : null;
  }
  return problem;
}

export function isDeviceNotFoundProblem(p: Problem): p is M.DeviceNotFoundProblem {
  return p.code === "device_not_found" &&
    p.type === "https://github.com/mathisarends/circadia/problems/device_not_found" &&
    p.status === 404;
}

export function isDeviceNotFoundProblemEmbedded(p: Problem): p is M.DeviceNotFoundProblemEmbedded {
  return p.code === "device_not_found" &&
    p.type === "https://github.com/mathisarends/circadia/problems/device_not_found" &&
    p.status === undefined;
}

export function isForbiddenOriginProblem(p: Problem): p is M.ForbiddenOriginProblem {
  return p.code === "forbidden_origin" &&
    p.type === "https://github.com/mathisarends/circadia/problems/forbidden_origin" &&
    p.status === 403;
}

export function isHomeRejectedProblem(p: Problem): p is M.HomeRejectedProblem {
  return p.code === "home_rejected" &&
    p.type === "https://github.com/mathisarends/circadia/problems/home_rejected" &&
    Object.hasOwn(p, "reason") &&
    p.status === 422;
}

export function isHomeRejectedProblemEmbedded(p: Problem): p is M.HomeRejectedProblemEmbedded {
  return p.code === "home_rejected" &&
    p.type === "https://github.com/mathisarends/circadia/problems/home_rejected" &&
    Object.hasOwn(p, "reason") &&
    p.status === undefined;
}

export function isIntentRejectedProblem(p: Problem): p is M.IntentRejectedProblem {
  return p.code === "intent_rejected" &&
    p.type === "https://github.com/mathisarends/circadia/problems/intent_rejected" &&
    p.status === 422;
}

export function isInternalServerProblem(p: Problem): p is M.InternalServerProblem {
  return p.code === "internal_error" &&
    p.type === "https://github.com/mathisarends/circadia/problems/internal_error" &&
    p.status === 500;
}

export function isObservationRejectedProblem(p: Problem): p is M.ObservationRejectedProblem {
  return p.code === "observation_rejected" &&
    p.type === "https://github.com/mathisarends/circadia/problems/observation_rejected" &&
    p.status === 422;
}

export function isPreviewNotHeldProblem(p: Problem): p is M.PreviewNotHeldProblem {
  return p.code === "preview_not_held" &&
    p.type === "https://github.com/mathisarends/circadia/problems/preview_not_held" &&
    p.status === 409;
}

export function isPreviewNotHeldProblemEmbedded(p: Problem): p is M.PreviewNotHeldProblemEmbedded {
  return p.code === "preview_not_held" &&
    p.type === "https://github.com/mathisarends/circadia/problems/preview_not_held" &&
    p.status === undefined;
}

export function isRequestValidationProblem(p: Problem): p is M.RequestValidationProblem {
  return p.code === "validation_error" &&
    p.type === "https://github.com/mathisarends/circadia/problems/validation_error" &&
    Object.hasOwn(p, "issues") &&
    p.status === 422;
}

export function isTimelineForbiddenProblem(p: Problem): p is M.TimelineForbiddenProblem {
  return p.code === "timeline_forbidden" &&
    p.type === "https://github.com/mathisarends/circadia/problems/timeline_forbidden" &&
    p.status === 403;
}

export function isTimelineUnauthenticatedProblem(p: Problem): p is M.TimelineUnauthenticatedProblem {
  return p.code === "timeline_unauthenticated" &&
    p.type === "https://github.com/mathisarends/circadia/problems/timeline_unauthenticated" &&
    p.status === 401;
}

export function isTimelineUnavailableProblem(p: Problem): p is M.TimelineUnavailableProblem {
  return p.code === "timeline_unavailable" &&
    p.type === "https://github.com/mathisarends/circadia/problems/timeline_unavailable" &&
    p.status === 503;
}

export function forOperation<P extends Problem>(
  ...matches: ((problem: Problem) => problem is P)[]
) {
  const problemFrom = (error: unknown): P | null => {
    if (!(error instanceof ProblemError)) return null;
    const problem = carriedProblem(error);
    if (!problem) return null;
    for (const match of matches) {
      if (match(problem)) return problem;
    }
    return null;
  };

  return <Call extends (...args: never[]) => unknown>(call: Call) =>
    Object.assign(call, { problemFrom });
}
