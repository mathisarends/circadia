import { Resource } from "../context.js";
import { operations } from "../problems.js";
import type * as M from "../models.js";
import type { HttpOptions } from "../runtime/http.js";
import { path } from "../runtime/url.js";

export class TimelineApi extends Resource {
  /**
   * Catch up in delivery order after a sequence number
   *
   * HTTP GET /api/v1/timeline/events
   */
  readonly events = Object.assign((
    input: {
      room?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      device?: string | null;
      kind?: M.Kind | null;
      after?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<M.Page> => {
    return Resource.context(this).http.get("/api/v1/timeline/events", {
      ...options,
      operation: "timeline.events",
      responses: { "200": ["application/json"] },
      query: {
        room: input.room,
        since: input.since,
        until: input.until,
        limit: input.limit,
        device: input.device,
        kind: input.kind,
        after: input.after,
      },
    });
  }, { problemFrom: operations.TimelineEventsProblem });

  /**
   * Read private home and room evidence with a people token
   *
   * HTTP GET /api/v1/timeline/people
   */
  readonly people = Object.assign((
    options?: HttpOptions,
  ): Promise<M.Household> => {
    return Resource.context(this).http.get("/api/v1/timeline/people", {
      ...options,
      operation: "timeline.people",
      responses: { "200": ["application/json"] },
    });
  }, { problemFrom: operations.TimelinePeopleProblem });

  /**
   * List overlapping periods, newest first
   *
   * HTTP GET /api/v1/timeline/periods
   */
  readonly periods = Object.assign((
    input: {
      room?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      device?: string | null;
      metric?: M.Metric | null;
      offset?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<M.Period[]> => {
    return Resource.context(this).http.get("/api/v1/timeline/periods", {
      ...options,
      operation: "timeline.periods",
      responses: { "200": ["application/json"] },
      query: {
        room: input.room,
        since: input.since,
        until: input.until,
        limit: input.limit,
        device: input.device,
        metric: input.metric,
        offset: input.offset,
      },
    });
  }, { problemFrom: operations.TimelinePeriodsProblem });

  /**
   * Submit recent voice recognition metadata with an observation token
   *
   * HTTP POST /api/v1/timeline/observations/speaker
   */
  readonly recognize = Object.assign((
    input: { body: M.SpeakerReport },
    options?: HttpOptions,
  ): Promise<M.ReceiptSchema> => {
    return Resource.context(this).http.post(
      "/api/v1/timeline/observations/speaker",
      {
        ...options,
        operation: "timeline.recognize",
        responses: { "202": ["application/json"] },
        body: input.body,
      },
    );
  }, { problemFrom: operations.TimelineRecognizeProblem });

  /**
   * Catch up on private phone and voice reports
   *
   * HTTP GET /api/v1/timeline/people/events
   */
  readonly reports = Object.assign((
    input: {
      room?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      person?: string | null;
      kind?: M.Kind | null;
      after?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<M.Page> => {
    return Resource.context(this).http.get("/api/v1/timeline/people/events", {
      ...options,
      operation: "timeline.reports",
      responses: { "200": ["application/json"] },
      query: {
        room: input.room,
        since: input.since,
        until: input.until,
        limit: input.limit,
        person: input.person,
        kind: input.kind,
        after: input.after,
      },
    });
  }, { problemFrom: operations.TimelineReportsProblem });

  /**
   * Publish a non-retained request to the engine
   *
   * HTTP POST /api/v1/timeline/rooms/{room}/intent
   */
  readonly request = Object.assign((
    input: { room: string; body: M.IntentSchema },
    options?: HttpOptions,
  ): Promise<M.ReceiptSchema> => {
    return Resource.context(this).http.post(
      path`/api/v1/timeline/rooms/${input.room}/intent`,
      {
        ...options,
        operation: "timeline.request",
        responses: { "202": ["application/json"] },
        body: input.body,
      },
    );
  }, { problemFrom: operations.TimelineRequestProblem });

  /**
   * Read the last known room states and their event cursor
   *
   * HTTP GET /api/v1/timeline/state
   */
  readonly state = Object.assign((
    input: { room?: string | null } = {},
    options?: HttpOptions,
  ): Promise<M.Snapshot> => {
    return Resource.context(this).http.get("/api/v1/timeline/state", {
      ...options,
      operation: "timeline.state",
      responses: { "200": ["application/json"] },
      query: { room: input.room },
    });
  }, { problemFrom: operations.TimelineStateProblem });

  /**
   * List individual home and room stays, newest first
   *
   * HTTP GET /api/v1/timeline/people/stays
   */
  readonly stays = Object.assign((
    input: {
      room?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      person?: string | null;
      metric?: M.Place | null;
      offset?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<M.Stay[]> => {
    return Resource.context(this).http.get("/api/v1/timeline/people/stays", {
      ...options,
      operation: "timeline.stays",
      responses: { "200": ["application/json"] },
      query: {
        room: input.room,
        since: input.since,
        until: input.until,
        limit: input.limit,
        person: input.person,
        metric: input.metric,
        offset: input.offset,
      },
    });
  }, { problemFrom: operations.TimelineStaysProblem });
}
