import type { Schemas } from '@forge/api-client';

/**
 * The one place the app talks to the FORGE API.
 *
 * - Adds the access token.
 * - On a 401 it refreshes once and retries. Refresh tokens are single use, so concurrent
 *   requests share one refresh instead of racing (a second refresh with the same token
 *   would look like token theft to the server and end the session).
 * - When the session cannot be renewed it clears the stored tokens and tells the app.
 */

export type Tokens = Pick<Schemas['TokenPair'], 'access_token' | 'refresh_token'>;

export interface TokenStore {
  load(): Promise<Tokens | null>;
  save(tokens: Tokens): Promise<void>;
  clear(): Promise<void>;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: unknown = null,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

/** The request never reached the server, or the server did not answer in time. */
export class NetworkError extends Error {
  constructor(message = 'Could not reach the server.') {
    super(message);
    this.name = 'NetworkError';
  }
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

interface RequestOptions {
  body?: unknown;
  query?: Record<string, string | number | undefined>;
  /** Public routes (register, login) send no token and never trigger a refresh. */
  anonymous?: boolean;
}

interface Config {
  baseUrl: string;
  store: TokenStore;
  onSessionEnded: () => void;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}

export interface ApiClient {
  request<T>(method: Method, path: string, options?: RequestOptions): Promise<T>;
  setTokens(tokens: Tokens): Promise<void>;
  clearTokens(): Promise<void>;
  hasSession(): Promise<boolean>;
}

export function createApiClient(config: Config): ApiClient {
  const { baseUrl, store, onSessionEnded } = config;
  const doFetch = config.fetchImpl ?? fetch;
  const timeoutMs = config.timeoutMs ?? 10_000;

  let tokens: Tokens | null | undefined; // undefined = not loaded from storage yet
  let refreshing: Promise<Tokens | null> | null = null;

  async function current(): Promise<Tokens | null> {
    if (tokens === undefined) tokens = await store.load();
    return tokens;
  }

  async function send(method: Method, path: string, options: RequestOptions, access?: string) {
    const query = Object.entries(options.query ?? {})
      .filter((entry): entry is [string, string | number] => entry[1] !== undefined)
      .map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`)
      .join('&');
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await doFetch(`${baseUrl}${path}${query ? `?${query}` : ''}`, {
        method,
        signal: controller.signal,
        headers: {
          Accept: 'application/json',
          ...(options.body === undefined ? {} : { 'Content-Type': 'application/json' }),
          ...(access ? { Authorization: `Bearer ${access}` } : {}),
        },
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
      });
    } catch {
      throw new NetworkError();
    } finally {
      clearTimeout(timer);
    }
  }

  async function parse<T>(response: Response): Promise<T> {
    if (response.status === 204) return undefined as T;
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      // An empty or non-JSON body is handled below as a plain failure.
    }
    if (response.ok) return payload as T;
    const error = (payload as { error?: { code?: string; message?: string; details?: unknown } } | null)
      ?.error;
    throw new ApiError(
      response.status,
      error?.code ?? 'http_error',
      error?.message ?? `The server answered ${response.status}.`,
      error?.details ?? null,
    );
  }

  async function endSession(): Promise<void> {
    tokens = null;
    await store.clear();
    onSessionEnded();
  }

  function refresh(using: Tokens): Promise<Tokens | null> {
    refreshing ??= (async () => {
      try {
        const response = await send(
          'POST',
          '/api/v1/auth/refresh',
          { body: { refresh_token: using.refresh_token } },
          undefined,
        );
        const pair = await parse<Schemas['TokenPair']>(response);
        tokens = { access_token: pair.access_token, refresh_token: pair.refresh_token };
        await store.save(tokens);
        return tokens;
      } catch (error) {
        // Offline is not a reason to sign someone out: keep the tokens and report it.
        if (error instanceof NetworkError) throw error;
        await endSession();
        return null;
      } finally {
        refreshing = null;
      }
    })();
    return refreshing;
  }

  return {
    async request<T>(method: Method, path: string, options: RequestOptions = {}): Promise<T> {
      if (options.anonymous) return parse<T>(await send(method, path, options));

      const held = await current();
      if (!held) throw new ApiError(401, 'unauthenticated', 'Please sign in.');
      const first = await send(method, path, options, held.access_token);
      if (first.status !== 401) return parse<T>(first);

      // Another request may already have refreshed while this one was in flight.
      const latest = tokens && tokens.access_token !== held.access_token ? tokens : await refresh(held);
      if (!latest) throw new ApiError(401, 'session_ended', 'Please sign in again.');
      const second = await send(method, path, options, latest.access_token);
      if (second.status === 401) {
        await endSession();
        throw new ApiError(401, 'session_ended', 'Please sign in again.');
      }
      return parse<T>(second);
    },

    async setTokens(next: Tokens) {
      tokens = { access_token: next.access_token, refresh_token: next.refresh_token };
      await store.save(tokens);
    },

    async clearTokens() {
      tokens = null;
      await store.clear();
    },

    async hasSession() {
      return (await current()) !== null;
    },
  };
}
