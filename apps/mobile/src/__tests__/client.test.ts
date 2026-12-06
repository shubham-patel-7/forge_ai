import { ApiError, createApiClient, NetworkError, type TokenStore, type Tokens } from '@/api/client';

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;

function json(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), { status });
}

function setup(handler: Handler, initial: Tokens | null = { access_token: 'a1', refresh_token: 'r1' }) {
  let stored = initial;
  const calls: { url: string; auth: string | undefined; body: string | undefined }[] = [];
  const store: TokenStore = {
    load: async () => stored,
    save: async (tokens) => {
      stored = tokens;
    },
    clear: async () => {
      stored = null;
    },
  };
  const onSessionEnded = jest.fn();
  const fetchImpl = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input);
    const headers = init.headers as Record<string, string>;
    calls.push({ url, auth: headers.Authorization, body: init.body as string | undefined });
    return handler(url, init);
  }) as typeof fetch;
  const client = createApiClient({ baseUrl: 'http://api', store, onSessionEnded, fetchImpl });
  return { client, calls, onSessionEnded, stored: () => stored };
}

const fresh = { access_token: 'a2', refresh_token: 'r2', token_type: 'bearer', expires_in: 900 };

describe('api client', () => {
  it('sends the access token and returns the body', async () => {
    const { client, calls } = setup(() => json(200, { ok: true }));
    await expect(client.request('GET', '/api/v1/users/me')).resolves.toEqual({ ok: true });
    expect(calls).toEqual([{ url: 'http://api/api/v1/users/me', auth: 'Bearer a1', body: undefined }]);
  });

  it('refreshes once on 401, stores the new pair and retries', async () => {
    const { client, calls, stored, onSessionEnded } = setup((url, init) => {
      if (url.endsWith('/auth/refresh')) return json(200, fresh);
      const auth = (init.headers as Record<string, string>).Authorization;
      return auth === 'Bearer a2' ? json(200, { ok: true }) : json(401, { error: { code: 'invalid_token' } });
    });
    await expect(client.request('GET', '/x')).resolves.toEqual({ ok: true });
    expect(calls.map((c) => c.url)).toEqual(['http://api/x', 'http://api/api/v1/auth/refresh', 'http://api/x']);
    expect(calls[1]?.body).toBe(JSON.stringify({ refresh_token: 'r1' }));
    expect(calls[1]?.auth).toBeUndefined();
    expect(stored()).toEqual({ access_token: 'a2', refresh_token: 'r2' });
    expect(onSessionEnded).not.toHaveBeenCalled();
  });

  it('shares one refresh between concurrent requests', async () => {
    let refreshes = 0;
    const { client } = setup(async (url, init) => {
      if (url.endsWith('/auth/refresh')) {
        refreshes += 1;
        await new Promise((resolve) => setTimeout(resolve, 5));
        return json(200, fresh);
      }
      const auth = (init.headers as Record<string, string>).Authorization;
      return auth === 'Bearer a2' ? json(200, { url }) : json(401, { error: { code: 'invalid_token' } });
    });
    const results = await Promise.all(['/a', '/b', '/c'].map((p) => client.request('GET', p)));
    expect(results).toHaveLength(3);
    expect(refreshes).toBe(1);
  });

  it('ends the session when the refresh token is refused', async () => {
    const { client, stored, onSessionEnded } = setup((url) =>
      url.endsWith('/auth/refresh')
        ? json(401, { error: { code: 'refresh_token_reused', message: 'Ended for safety.' } })
        : json(401, { error: { code: 'invalid_token' } }),
    );
    await expect(client.request('GET', '/x')).rejects.toMatchObject({ status: 401, code: 'session_ended' });
    expect(stored()).toBeNull();
    expect(onSessionEnded).toHaveBeenCalledTimes(1);
  });

  it('keeps the session when the network fails during refresh', async () => {
    const { client, stored, onSessionEnded } = setup((url) => {
      if (url.endsWith('/auth/refresh')) throw new TypeError('Network request failed');
      return json(401, { error: { code: 'invalid_token' } });
    });
    await expect(client.request('GET', '/x')).rejects.toBeInstanceOf(NetworkError);
    expect(stored()).toEqual({ access_token: 'a1', refresh_token: 'r1' });
    expect(onSessionEnded).not.toHaveBeenCalled();
  });

  it('turns the API error shape into ApiError', async () => {
    const { client } = setup(() =>
      json(422, { error: { code: 'goal_not_available', message: 'Not available.', details: { reason: 'underweight' } } }),
    );
    const error = await client.request('PUT', '/api/v1/profile', { body: {} }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: 'goal_not_available', details: { reason: 'underweight' } });
  });

  it('never sends a token to public routes and never refreshes for them', async () => {
    const { client, calls } = setup(() => json(401, { error: { code: 'invalid_credentials', message: 'No.' } }));
    await expect(
      client.request('POST', '/api/v1/auth/login', { anonymous: true, body: { email: 'a', password: 'b' } }),
    ).rejects.toMatchObject({ code: 'invalid_credentials' });
    expect(calls).toHaveLength(1);
    expect(calls[0]?.auth).toBeUndefined();
  });

  it('refuses to call protected routes without a session', async () => {
    const { client, calls } = setup(() => json(200, {}), null);
    await expect(client.request('GET', '/x')).rejects.toMatchObject({ code: 'unauthenticated' });
    expect(calls).toHaveLength(0);
    await expect(client.hasSession()).resolves.toBe(false);
  });

  it('handles 204 and query strings', async () => {
    const { client, calls } = setup(() => json(204, null));
    await expect(client.request('DELETE', '/w', { query: { limit: 5, cursor: undefined } })).resolves.toBeUndefined();
    expect(calls[0]?.url).toBe('http://api/w?limit=5');
  });
});
