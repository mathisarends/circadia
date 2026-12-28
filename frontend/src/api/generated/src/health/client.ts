import { Resource } from "../context.ts";
import type { HttpOptions } from "../transport/http.ts";
import type { HealthResponse } from "./models.ts";

export class HealthClient extends Resource {
  /**
   * Tell whether the API is up
   *
   * HTTP GET /health
   */
  readonly get = (options?: HttpOptions): Promise<HealthResponse> => {
    return Resource.context(this).http.get("/health", {
      ...options,
      operation: "health.get",
      responses: { "200": ["application/json"] },
    });
  };
}
