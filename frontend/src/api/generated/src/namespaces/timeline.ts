import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { HttpOptions } from "../runtime/http.js";
import { path } from "../runtime/url.js";

export class TimelineApi extends Resource {
  /**
   * Catch up in delivery order after a sequence number
   *
   * HTTP GET /api/v1/timeline/events
   */
  events(
    input: {
      room?: string | null;
      device?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      kind?: M.Kind | null;
      after?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<M.Page> {
    return Resource.context(this).http.get("/api/v1/timeline/events", {
      ...options,
      operation: "timeline.events",
      responses: { "200": ["application/json"] },
      query: {
        room: input.room,
        device: input.device,
        since: input.since,
        until: input.until,
        limit: input.limit,
        kind: input.kind,
        after: input.after,
      },
    });
  }

  /**
   * List overlapping periods, newest first
   *
   * HTTP GET /api/v1/timeline/periods
   */
  periods(
    input: {
      room?: string | null;
      device?: string | null;
      since?: string | null;
      until?: string | null;
      limit?: number;
      metric?: M.Metric | null;
      offset?: number;
    } = {},
    options?: HttpOptions,
  ): Promise<M.Period[]> {
    return Resource.context(this).http.get("/api/v1/timeline/periods", {
      ...options,
      operation: "timeline.periods",
      responses: { "200": ["application/json"] },
      query: {
        room: input.room,
        device: input.device,
        since: input.since,
        until: input.until,
        limit: input.limit,
        metric: input.metric,
        offset: input.offset,
      },
    });
  }

  /**
   * Publish a non-retained request to the engine
   *
   * HTTP POST /api/v1/timeline/rooms/{room}/intent
   */
  request(
    input: { room: string; body: M.IntentSchema },
    options?: HttpOptions,
  ): Promise<M.ReceiptSchema> {
    return Resource.context(this).http.post(
      path`/api/v1/timeline/rooms/${input.room}/intent`,
      {
        ...options,
        operation: "timeline.request",
        responses: { "202": ["application/json"] },
        body: input.body,
      },
    );
  }

  /**
   * Read the last known room states and their event cursor
   *
   * HTTP GET /api/v1/timeline/state
   */
  state(
    input: { room?: string | null } = {},
    options?: HttpOptions,
  ): Promise<M.Snapshot> {
    return Resource.context(this).http.get("/api/v1/timeline/state", {
      ...options,
      operation: "timeline.state",
      responses: { "200": ["application/json"] },
      query: { room: input.room },
    });
  }
}
