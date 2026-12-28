import { makeContext, type ClientOptions } from "./context.ts";
import { HealthClient } from "./health/client.ts";
import { HomeClient } from "./home/client.ts";
import { PreviewClient } from "./preview/client.ts";
import { SimulationClient } from "./simulation/client.ts";
import { TimelineClient } from "./timeline/client.ts";

export interface Client extends AsyncDisposable {
  readonly health: HealthClient;
  readonly home: HomeClient;
  readonly preview: PreviewClient;
  readonly simulation: SimulationClient;
  readonly timeline: TimelineClient;
  close(): Promise<void>;
}

export function createClient(config: ClientOptions): Client {
  const ctx = makeContext(config, createClient);
  return {
    health: new HealthClient(ctx),
    home: new HomeClient(ctx),
    preview: new PreviewClient(ctx),
    simulation: new SimulationClient(ctx),
    timeline: new TimelineClient(ctx),
    close: ctx.close,
    [Symbol.asyncDispose]: ctx.close,
  };
}
