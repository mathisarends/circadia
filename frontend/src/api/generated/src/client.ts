import { makeContext, type ClientOptions } from "./context.js";
import { HealthApi } from "./namespaces/health.js";
import { HomeApi } from "./namespaces/home.js";
import { PreviewApi } from "./namespaces/preview.js";
import { SimulationApi } from "./namespaces/simulation.js";
import { TimelineApi } from "./namespaces/timeline.js";

export interface Client extends AsyncDisposable {
  readonly health: HealthApi;
  readonly home: HomeApi;
  readonly preview: PreviewApi;
  readonly simulation: SimulationApi;
  readonly timeline: TimelineApi;
  close(): Promise<void>;
}

export function createClient(config: ClientOptions): Client {
  const ctx = makeContext(config, createClient);
  return {
    health: new HealthApi(ctx),
    home: new HomeApi(ctx),
    preview: new PreviewApi(ctx),
    simulation: new SimulationApi(ctx),
    timeline: new TimelineApi(ctx),
    close: ctx.close,
    [Symbol.asyncDispose]: ctx.close,
  };
}
