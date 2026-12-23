import { makeContext, type ClientOptions } from "./context.js";
import { HealthApi } from "./features/health.js";
import { HomeApi } from "./features/home.js";
import { PreviewApi } from "./features/preview.js";
import { SimulationApi } from "./features/simulation.js";

export interface Client {
  readonly health: HealthApi;
  readonly home: HomeApi;
  readonly preview: PreviewApi;
  readonly simulation: SimulationApi;
  close(): Promise<void>;
}

export function createClient(config: ClientOptions): Client {
  const ctx = makeContext(config);
  return {
    health: new HealthApi(ctx),
    home: new HomeApi(ctx),
    preview: new PreviewApi(ctx),
    simulation: new SimulationApi(ctx),
    close: ctx.close,
  };
}
