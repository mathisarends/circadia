import { Resource } from "../context.ts";
import type { HttpOptions } from "../transport/http.ts";
import { path } from "../transport/url.ts";
import type {
  Household,
  IntentSchema,
  Kind,
  Metric,
  Page,
  Period,
  Place,
  ReceiptSchema,
  Snapshot,
  SpeakerReport,
  Stay,
} from "./models.ts";
import {
  withEventsErrors,
  withPeopleErrors,
  withPeriodsErrors,
  withRecognizeErrors,
  withReportsErrors,
  withRequestErrors,
  withStateErrors,
  withStaysErrors,
} from "./errors.ts";

export class TimelineClient extends Resource {
  /**
   * Catch up in delivery order after a sequence number
   *
   * HTTP GET /api/v1/timeline/events
   */
  readonly events = withEventsErrors((
    input: {
      room?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      device?: string | null;
      kind?: Kind | null;
      after?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<Page> => {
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
  });

  /**
   * Read private home and room evidence with a people token
   *
   * HTTP GET /api/v1/timeline/people
   */
  readonly people = withPeopleErrors((
    options?: HttpOptions,
  ): Promise<Household> => {
    return Resource.context(this).http.get("/api/v1/timeline/people", {
      ...options,
      operation: "timeline.people",
      responses: { "200": ["application/json"] },
    });
  });

  /**
   * List overlapping periods, newest first
   *
   * HTTP GET /api/v1/timeline/periods
   */
  readonly periods = withPeriodsErrors((
    input: {
      room?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      device?: string | null;
      metric?: Metric | null;
      offset?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<Period[]> => {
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
  });

  /**
   * Submit recent voice recognition metadata with an observation token
   *
   * HTTP POST /api/v1/timeline/observations/speaker
   */
  readonly recognize = withRecognizeErrors((
    input: { body: SpeakerReport },
    options?: HttpOptions,
  ): Promise<ReceiptSchema> => {
    return Resource.context(this).http.post(
      "/api/v1/timeline/observations/speaker",
      {
        ...options,
        operation: "timeline.recognize",
        responses: { "202": ["application/json"] },
        body: input.body,
      },
    );
  });

  /**
   * Catch up on private phone and voice reports
   *
   * HTTP GET /api/v1/timeline/people/events
   */
  readonly reports = withReportsErrors((
    input: {
      room?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      person?: string | null;
      kind?: Kind | null;
      after?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<Page> => {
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
  });

  /**
   * Publish a non-retained request to the engine
   *
   * HTTP POST /api/v1/timeline/rooms/{room}/intent
   */
  readonly request = withRequestErrors((
    input: { room: string; body: IntentSchema },
    options?: HttpOptions,
  ): Promise<ReceiptSchema> => {
    return Resource.context(this).http.post(
      path`/api/v1/timeline/rooms/${input.room}/intent`,
      {
        ...options,
        operation: "timeline.request",
        responses: { "202": ["application/json"] },
        body: input.body,
      },
    );
  });

  /**
   * Read the last known room states and their event cursor
   *
   * HTTP GET /api/v1/timeline/state
   */
  readonly state = withStateErrors((
    input: { room?: string | null } = {},
    options?: HttpOptions,
  ): Promise<Snapshot> => {
    return Resource.context(this).http.get("/api/v1/timeline/state", {
      ...options,
      operation: "timeline.state",
      responses: { "200": ["application/json"] },
      query: { room: input.room },
    });
  });

  /**
   * List individual home and room stays, newest first
   *
   * HTTP GET /api/v1/timeline/people/stays
   */
  readonly stays = withStaysErrors((
    input: {
      room?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      person?: string | null;
      metric?: Place | null;
      offset?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<Stay[]> => {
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
  });
}
