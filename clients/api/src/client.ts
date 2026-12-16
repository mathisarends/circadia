import { makeContext, type ClientOptions } from "./context.js";
import { FloorplanApi } from "./features/floorplan.js";
import { HistoryApi } from "./features/history.js";
import { HomeApi } from "./features/home.js";
import { HttpApi } from "./features/http.js";
import { PreviewApi } from "./features/preview.js";
import { RoomsApi } from "./features/rooms.js";

export interface Client {
  readonly floorplan: FloorplanApi;
  readonly history: HistoryApi;
  readonly home: HomeApi;
  readonly http: HttpApi;
  readonly preview: PreviewApi;
  readonly rooms: RoomsApi;
  close(): Promise<void>;
}

export function createClient(config: ClientOptions): Client {
  const ctx = makeContext(config);
  return {
    floorplan: new FloorplanApi(ctx),
    history: new HistoryApi(ctx),
    home: new HomeApi(ctx),
    http: new HttpApi(ctx),
    preview: new PreviewApi(ctx),
    rooms: new RoomsApi(ctx),
    close: ctx.close,
  };
}
