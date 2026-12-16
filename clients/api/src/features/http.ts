import { Resource } from "../context.js";
import type * as M from "../models.js";
import type { HttpOptions } from "../runtime/http.js";

export class HttpApi extends Resource {
  /**
   * Health
   *
   * Answer while the server runs, whatever the state of Hue and MQTT.
   *
   * HTTP GET /api/health
   */
  health(options?: HttpOptions): Promise<M.Health> {
    return this.http.get("/api/health", options);
  }
}
