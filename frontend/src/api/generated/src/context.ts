import { sessionAuth, type ClientAuth } from "./runtime/auth.js";
import { createHttp, type Http, type HttpConfig } from "./runtime/http.js";
import { RpcClient } from "./runtime/rpc/client.js";
import type { RpcConnectionState } from "./runtime/rpc/index.js";

export interface ClientOptions extends HttpConfig {
  auth?: ClientAuth;
  rpc?: Omit<RpcOptions, "lazy" | "signal" | "credentials" | "onCredentialsExpired">;
}

type RpcOptions = NonNullable<Parameters<typeof RpcClient.connect>[0]>;

/** Options for a session's dedicated RPC connection. */
export interface RpcConnectOptions {
  /** Reconnect dropped sockets; defaults to `false`. */
  reconnect?: boolean;
  /** Cancels opening; aborting it later closes the connection. */
  signal?: AbortSignal;
  onStateChange?: RpcOptions["onStateChange"];
}

/** A dedicated RPC connection and the context of its API classes. */
export interface Connection {
  client: RpcClient;
  context: Context;
}

export interface Context {
  http: Http;
  signal(signal?: AbortSignal): AbortSignal;
  close(): Promise<void>;
  rpc(): Promise<RpcClient>;
  connect(options?: RpcConnectOptions): Promise<Connection>;
}

/** Gives the generated API classes their client's shared transports. */
export abstract class Resource {
  readonly #context: Context;

  constructor(parent: Context | Resource) {
    this.#context = parent instanceof Resource ? parent.#context : parent;
  }

  protected get http(): Http {
    return this.#context.http;
  }

  /** Combine a caller's signal with the client's lifetime. */
  protected signal(signal?: AbortSignal): AbortSignal {
    return this.#context.signal(signal);
  }

  protected rpc(): Promise<RpcClient> {
    return this.#context.rpc();
  }

  /** Open a dedicated RPC connection for a session class. */
  protected static connection(resource: Resource, options?: RpcConnectOptions): Promise<Connection> {
    return resource.#context.connect(options);
  }
}

/** A dedicated RPC connection that runs one namespace's operations. */
export abstract class Session extends Resource implements AsyncDisposable {
  readonly #client: RpcClient;

  constructor(connection: Connection) {
    super(connection.context);
    this.#client = connection.client;
  }

  get state(): RpcConnectionState {
    return this.#client.state;
  }

  /** Settles once the connection has closed for good. */
  get closed(): Promise<unknown> {
    return this.#client.closed;
  }

  close(): Promise<void> {
    return this.#client.close();
  }

  [Symbol.asyncDispose](): Promise<void> {
    return this.close();
  }
}

function resolveBaseUrl(value: string): string {
  if (/^[a-z][a-z0-9+.-]*:/i.test(value)) return value;
  if (!value.trim() || !globalThis.location || /^[\/\\]{2}/.test(value.trim())) {
    throw new TypeError("Relative baseUrl requires a browser and a same-origin path");
  }
  const url = new URL(value, globalThis.location.href);
  if (url.origin !== globalThis.location.origin) {
    throw new TypeError("Relative baseUrl must stay on the page origin");
  }
  return url.href;
}

export function makeContext(options: ClientOptions): Context {
  const config = { ...options, baseUrl: resolveBaseUrl(options.baseUrl) };
  const life = new AbortController();
  const auth = sessionAuth(config, config.auth, life.signal);
  const http = createHttp({...config, fetch: auth.fetchFor("http")}, life.signal);
  function openRpc(lifetime: AbortSignal, options: Pick<RpcOptions, "lazy" | "reconnect" | "onStateChange">): Promise<RpcClient> {
    const versions = new Map<string, number>();
    return RpcClient.connect({
      baseUrl: config.baseUrl.replace(/^http/i, "ws").replace(/\/$/, ""),
      ...config.rpc, ...options, signal: lifetime,
      ...(config.auth && {
        credentials: async (endpoint, openingSignal) => {
          const signal = openingSignal ? AbortSignal.any([openingSignal, lifetime]) : lifetime;
          const url = new URL(endpoint.url);
          const { value, version } = await auth.credentials({transport:"rpc", url: new URL(url), signal});
          versions.set(url.href, version);
          for (const [key, entry] of Object.entries(value.query ?? {})) url.searchParams.set(key, entry);
          return {url, subprotocols: [...new Set([...(endpoint.subprotocols ?? []), ...(value.subprotocols ?? [])])]};
        },
        ...(config.auth.onCredentialsExpired && {onCredentialsExpired: ({endpoint, signal}) =>
          auth.renew(
            {transport:"rpc", url:new URL(endpoint.url), signal: AbortSignal.any([signal,lifetime])},
            versions.get(new URL(endpoint.url).href),
          )}),
      }),
    });
  }
  let opening: Promise<RpcClient> | undefined;
  async function rpc(): Promise<RpcClient> {
    life.signal.throwIfAborted();
    if (!opening) {
      const pending: Promise<RpcClient> = openRpc(life.signal, {lazy: true}).catch(error => {
        if (opening === pending) opening = undefined;
        throw error;
      });
      opening = pending;
      // The next call replaces a shared connection that closed for good.
      void pending.then(async client => {
        await client.closed;
        if (opening === pending) opening = undefined;
        await client.close();
      }).catch(() => {});
    }
    const client = await opening;
    life.signal.throwIfAborted();
    return client;
  }
  const connections = new Set<RpcClient>();
  async function connect(options: RpcConnectOptions = {}): Promise<Connection> {
    life.signal.throwIfAborted();
    const ended = new AbortController();
    const lifetime = AbortSignal.any([life.signal, ended.signal, ...(options.signal ? [options.signal] : [])]);
    const client = await openRpc(lifetime, {
      lazy: false, reconnect: options.reconnect ?? false, onStateChange: options.onStateChange,
    });
    if (lifetime.aborted) {
      await client.close();
      lifetime.throwIfAborted();
    }
    connections.add(client);
    lifetime.addEventListener("abort", () => void client.close(), {once:true});
    void client.closed.then(() => {
      connections.delete(client);
      ended.abort();
    });
    return {client, context: {
      ...context,
      signal: signal => signal ? AbortSignal.any([lifetime, signal]) : lifetime,
      rpc: async () => {
        lifetime.throwIfAborted();
        return client;
      },
      close: () => client.close(),
    }};
  }
  let closing: Promise<void> | undefined;
  function close(): Promise<void> {
    if (!closing) {
      const clients = [...connections].map(client => client.close());
      closing = Promise.all([opening?.then(client => client.close(), () => {}), ...clients]).then(() => {});
      life.abort();
    }
    return closing;
  }
  const context: Context = {
    http, close,
    signal: signal => signal ? AbortSignal.any([life.signal, signal]) : life.signal,
    rpc, connect,
  };
  return context;
}
