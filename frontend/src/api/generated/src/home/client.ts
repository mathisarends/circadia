import { Resource } from "../context.ts";
import type { HttpOptions } from "../transport/http.ts";
import type { HomeEventSchema, HomeSchema } from "./events.ts";
import type { HomeChangeSchema } from "./models.ts";
import { withChangeErrors } from "./errors.ts";
import type {
  WebSocketRequestOptions,
  WebSocketStream,
} from "../transport/websocket/core.ts";

export class HomeClient extends Resource {
  /**
   * Save the changed parts and return the home as it is now.
   *
   * WebSocket home.change
   */
  readonly change = withChangeErrors((
    params: HomeChangeSchema = {},
    options?: WebSocketRequestOptions,
  ): Promise<HomeSchema> => {
    return Resource.context(this).websocket().then(
      (c) => c.home.change(params, options),
    );
  });

  /**
   * Return the home as it is now
   *
   * HTTP GET /api/v1/home
   */
  readonly get = (options?: HttpOptions): Promise<HomeSchema> => {
    return Resource.context(this).http.get("/api/v1/home", {
      ...options,
      operation: "home.get",
      responses: { "200": ["application/json"] },
    });
  };

  /**
   * Send the whole home first, then every change.
   *
   * WebSocket home.watch
   */
  readonly watch = (
    options?: {
      readonly signal?: AbortSignal;
      readonly onReopen?: () => void | Promise<void>;
    },
  ): Promise<WebSocketStream<HomeEventSchema>> => {
    return Resource.context(this).websocket().then(
      (c) => c.home.watch(options),
    );
  };
}
