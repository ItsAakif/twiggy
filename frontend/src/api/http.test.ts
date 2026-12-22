import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, apiFetch, buildUrl, getToken, setToken } from './http';

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  setToken(null);
});

describe('buildUrl', () => {
  it('serializes query values and skips empty ones', () => {
    const url = buildUrl('http://api.test/', '/api/restaurants', {
      city: 'Pune',
      veg: true,
      max_price: 300,
      open_only: false,
      limit: 20,
      q: undefined,
      cuisine: '',
    });
    const parsed = new URL(url);
    expect(parsed.origin).toBe('http://api.test');
    expect(parsed.pathname).toBe('/api/restaurants');
    expect(parsed.searchParams.get('city')).toBe('Pune');
    expect(parsed.searchParams.get('veg')).toBe('true');
    expect(parsed.searchParams.get('max_price')).toBe('300');
    expect(parsed.searchParams.get('open_only')).toBe('false');
    expect(parsed.searchParams.get('limit')).toBe('20');
    expect(parsed.searchParams.has('q')).toBe(false);
    expect(parsed.searchParams.has('cuisine')).toBe(false);
  });
});

describe('apiFetch', () => {
  it('injects the in-memory bearer token when no explicit token is passed', async () => {
    setToken('jwt-123');
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { ok: true }));
    vi.stubGlobal('fetch', fetchMock);

    await apiFetch('http://api.test', '/api/cart');

    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Record<string, string>;
    expect(headers['Authorization']).toBe('Bearer jwt-123');
    expect(getToken()).toBe('jwt-123');
  });

  it('sends no Authorization header when there is no token', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { ok: true }));
    vi.stubGlobal('fetch', fetchMock);

    await apiFetch('http://api.test', '/api/cities');

    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Record<string, string>;
    expect(headers['Authorization']).toBeUndefined();
  });

  it('maps the frozen error envelope onto an ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(422, {
          error: {
            code: 'allergen_violation',
            message: 'Paneer Tikka contains peanut, which is on your allergen list.',
            details: { allergen: 'peanut', dish_id: 'D0001' },
          },
        }),
      ),
    );

    const promise = apiFetch('http://api.test', '/api/cart/items', {
      method: 'POST',
      body: { dish_id: 'D0001' },
    });

    await expect(promise).rejects.toMatchObject({
      code: 'allergen_violation',
      message: 'Paneer Tikka contains peanut, which is on your allergen list.',
      status: 422,
      details: { allergen: 'peanut', dish_id: 'D0001' },
    });
    await promise.catch((error: unknown) => {
      expect(error).toBeInstanceOf(ApiError);
    });
  });

  it('falls back to http_error when the error body is not the envelope', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response('proxy failure', { status: 502 })),
    );

    await expect(apiFetch('http://api.test', '/api/cart')).rejects.toMatchObject({
      code: 'http_error',
      status: 502,
    });
  });

  it('maps a network failure to network_error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')));

    await expect(apiFetch('http://api.test', '/api/cart')).rejects.toMatchObject({
      code: 'network_error',
      status: 0,
    });
  });

  it('serializes the method and JSON body', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { items: [] }));
    vi.stubGlobal('fetch', fetchMock);

    await apiFetch('http://api.test', '/api/cart/items', {
      method: 'POST',
      body: { dish_id: 'D0001', quantity: 2 },
    });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('http://api.test/api/cart/items');
    expect(init.method).toBe('POST');
    expect(init.body).toBe(JSON.stringify({ dish_id: 'D0001', quantity: 2 }));
    const headers = init.headers as Record<string, string>;
    expect(headers['Content-Type']).toBe('application/json');
  });

  it('returns the parsed body on success', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(jsonResponse(200, { token: 'abc' })),
    );
    await expect(apiFetch<{ token: string }>('http://api.test', '/api/auth/login')).resolves.toEqual(
      { token: 'abc' },
    );
  });
});
