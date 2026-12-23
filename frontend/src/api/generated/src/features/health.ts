import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { HttpOptions } from "../runtime/http.js";

export class HealthApi extends Resource {
  /**
   * Get Health
   *
   * HTTP GET /health
   */
  get(options?: HttpOptions): Promise<M.HealthResponse> {
    return this.http.get("/health", options);
  }
}
