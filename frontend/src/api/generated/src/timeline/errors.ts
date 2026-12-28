import {
  forOperation,
  isIntentRejectedProblem,
  isObservationRejectedProblem,
  isTimelineForbiddenProblem,
  isTimelineUnauthenticatedProblem,
  isTimelineUnavailableProblem,
} from "../problems.ts";
import type {
  IntentRejectedProblem,
  ObservationRejectedProblem,
  TimelineForbiddenProblem,
  TimelineUnauthenticatedProblem,
  TimelineUnavailableProblem,
} from "./models.ts";

export type EventsProblem = TimelineForbiddenProblem | TimelineUnauthenticatedProblem | TimelineUnavailableProblem;
export const withEventsErrors = forOperation<EventsProblem>(isTimelineForbiddenProblem, isTimelineUnauthenticatedProblem, isTimelineUnavailableProblem);

export type PeopleProblem = TimelineForbiddenProblem | TimelineUnauthenticatedProblem | TimelineUnavailableProblem;
export const withPeopleErrors = forOperation<PeopleProblem>(isTimelineForbiddenProblem, isTimelineUnauthenticatedProblem, isTimelineUnavailableProblem);

export type PeriodsProblem = TimelineForbiddenProblem | TimelineUnauthenticatedProblem | TimelineUnavailableProblem;
export const withPeriodsErrors = forOperation<PeriodsProblem>(isTimelineForbiddenProblem, isTimelineUnauthenticatedProblem, isTimelineUnavailableProblem);

export type RecognizeProblem = ObservationRejectedProblem | TimelineForbiddenProblem | TimelineUnauthenticatedProblem | TimelineUnavailableProblem;
export const withRecognizeErrors = forOperation<RecognizeProblem>(isObservationRejectedProblem, isTimelineForbiddenProblem, isTimelineUnauthenticatedProblem, isTimelineUnavailableProblem);

export type ReportsProblem = TimelineForbiddenProblem | TimelineUnauthenticatedProblem | TimelineUnavailableProblem;
export const withReportsErrors = forOperation<ReportsProblem>(isTimelineForbiddenProblem, isTimelineUnauthenticatedProblem, isTimelineUnavailableProblem);

export type RequestProblem = IntentRejectedProblem | TimelineForbiddenProblem | TimelineUnauthenticatedProblem | TimelineUnavailableProblem;
export const withRequestErrors = forOperation<RequestProblem>(isIntentRejectedProblem, isTimelineForbiddenProblem, isTimelineUnauthenticatedProblem, isTimelineUnavailableProblem);

export type StateProblem = TimelineForbiddenProblem | TimelineUnauthenticatedProblem | TimelineUnavailableProblem;
export const withStateErrors = forOperation<StateProblem>(isTimelineForbiddenProblem, isTimelineUnauthenticatedProblem, isTimelineUnavailableProblem);

export type StaysProblem = TimelineForbiddenProblem | TimelineUnauthenticatedProblem | TimelineUnavailableProblem;
export const withStaysErrors = forOperation<StaysProblem>(isTimelineForbiddenProblem, isTimelineUnauthenticatedProblem, isTimelineUnavailableProblem);
