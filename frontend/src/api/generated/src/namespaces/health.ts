import { Resource } from "../context.js";
import { operations } from "../problems.js";
import type * as M from "../models.js";
import type { HttpOptions } from "../runtime/http.js";

export class HealthApi extends Resource {
  /**
   * Tell whether the API is up
   *
   * HTTP GET /health
   */
  readonly get = Object.assign((
    options?: HttpOptions,
  ): Promise<M.HealthResponse> => {
    return Resource.context(this).http.get("/health", {
      ...options,
      operation: "health.get",
      responses: { "200": ["application/json"] },
    });
  }, { problemFrom: operations.HealthGetProblem });
}
