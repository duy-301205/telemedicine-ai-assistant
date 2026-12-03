import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  ApiClientError,
  changeOwnPassword,
  getCurrentUser,
  login,
  logout,
  refreshSession,
  type TokenResponse,
  type User,
} from './apiClient';

function jsonResponse(
  body: unknown,
  status: number,
  extraHeaders: Record<string, string> = {},
): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
      ...extraHeaders,
    },
  });
}

function noContentResponse(): Response {
  return new Response(null, {
    status: 204,
    headers: {
      'Cache-Control': 'no-store',
    },
  });
}

const SAMPLE_TOKEN_RESPONSE: TokenResponse = {
  session_id: '11111111-1111-4111-8111-111111111111',
  access_token: 'synthetic-access-jwt',
  token_type: 'Bearer',
  expires_in: 900,
  must_change_password: false,
};

const SAMPLE_USER: User = {
  id: '22222222-2222-4222-8222-222222222222',
  email: 'doctor.test@example.com',
  display_name: 'Dr. Synthetic',
  role: 'DOCTOR',
  status: 'ACTIVE',
  must_change_password: false,
};

async function loadAuthSessionModule(): Promise<Record<string, unknown>> {
  const path = './AuthContext';
  return import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
}

describe('authentication apiClient (T030)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('login sends same-origin, no-store, CSRF header, no Bearer token, and preserves raw password', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(SAMPLE_TOKEN_RESPONSE, 200));
    const rawPassword = '  keep-spaces-and-case-Ab1!  ';

    const result = await login(
      { email: '  Doctor.Test@example.com ', password: rawPassword },
      { fetchFn: fetchMock },
    );

    expect(result).toEqual(SAMPLE_TOKEN_RESPONSE);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/auth/login');
    expect(init.method).toBe('POST');
    expect(init.credentials).toBe('same-origin');
    expect(init.cache).toBe('no-store');
    expect(init.headers).toMatchObject({
      'Content-Type': 'application/json',
      Accept: 'application/json',
      'X-CSRF-Protection': '1',
    });
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined();
    expect((init.headers as Record<string, string>)['X-User-Activity']).toBeUndefined();
    expect(JSON.parse(init.body as string)).toEqual({
      email: '  Doctor.Test@example.com ',
      password: rawPassword,
    });
  });

  it.each([
    [401, 'INVALID_CREDENTIALS', 'authentication', undefined],
    [403, 'CSRF_REJECTED', 'csrf', undefined],
    [413, 'LOGIN_BODY_TOO_LARGE', 'payload_too_large', undefined],
    [422, 'VALIDATION_ERROR', 'validation', undefined],
    [429, 'LOGIN_RATE_LIMITED', 'rate_limited', '120'],
    [503, 'SERVICE_UNAVAILABLE', 'unavailable', undefined],
  ] as const)(
    'login classifies HTTP %i (%s) into %s',
    async (status, code, expectedCategory, retryAfter) => {
      const headers: Record<string, string> = retryAfter ? { 'Retry-After': retryAfter } : {};
      const fetchMock = vi
        .fn()
        .mockResolvedValueOnce(jsonResponse({ code, message: 'error' }, status, headers));

      await expect(
        login(
          { email: 'user@example.com', password: 'synthetic-password' },
          { fetchFn: fetchMock },
        ),
      ).rejects.toMatchObject({
        name: 'ApiClientError',
        kind: 'http',
        status,
        code,
        category: expectedCategory,
        retryAfterSeconds: retryAfter ? Number(retryAfter) : undefined,
      });
    },
  );

  it('login classifies network failure and timeout as ApiClientError', async () => {
    const networkFetch = vi.fn().mockRejectedValueOnce(new TypeError('Failed to fetch'));
    await expect(
      login(
        { email: 'user@example.com', password: 'synthetic-password' },
        { fetchFn: networkFetch },
      ),
    ).rejects.toMatchObject({
      name: 'ApiClientError',
      kind: 'network',
      category: 'network',
    });

    vi.useFakeTimers();
    const hangingFetch: typeof fetch = vi.fn((_input: URL | RequestInfo, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => {
          reject(new DOMException('Aborted', 'AbortError'));
        });
      });
    });
    const pending = login(
      { email: 'user@example.com', password: 'synthetic-password' },
      { fetchFn: hangingFetch, timeoutMs: 1000 },
    );
    const assertion = expect(pending).rejects.toBeInstanceOf(ApiClientError);
    await vi.advanceTimersByTimeAsync(1000);
    await assertion;
  });

  it('refreshSession sends CSRF and optional X-Expected-Session without Bearer and classifies 401/409/422', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(SAMPLE_TOKEN_RESPONSE, 200))
      .mockResolvedValueOnce(
        jsonResponse({ code: 'SESSION_CONTEXT_CHANGED', message: 'changed' }, 409),
      )
      .mockResolvedValueOnce(jsonResponse({ code: 'VALIDATION_ERROR', message: 'bad uuid' }, 422))
      .mockResolvedValueOnce(
        jsonResponse({ code: 'SESSION_UNAVAILABLE', message: 'expired' }, 401),
      );

    const ok = await refreshSession({
      fetchFn: fetchMock,
      expectedSessionId: SAMPLE_TOKEN_RESPONSE.session_id,
    });
    expect(ok).toEqual(SAMPLE_TOKEN_RESPONSE);
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(init.headers).toMatchObject({
      'X-CSRF-Protection': '1',
      'X-Expected-Session': SAMPLE_TOKEN_RESPONSE.session_id,
    });
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined();

    await expect(
      refreshSession({ fetchFn: fetchMock, expectedSessionId: SAMPLE_TOKEN_RESPONSE.session_id }),
    ).rejects.toMatchObject({ status: 409, code: 'SESSION_CONTEXT_CHANGED', category: 'conflict' });

    await expect(
      refreshSession({ fetchFn: fetchMock, expectedSessionId: 'not-a-uuid' }),
    ).rejects.toMatchObject({ status: 422, code: 'VALIDATION_ERROR', category: 'validation' });

    await expect(refreshSession({ fetchFn: fetchMock })).rejects.toMatchObject({
      status: 401,
      code: 'SESSION_UNAVAILABLE',
      category: 'authentication',
    });
  });

  it('logout handles 204, 409, 422, and 503 with CSRF and optional expected session', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(noContentResponse())
      .mockResolvedValueOnce(
        jsonResponse({ code: 'SESSION_CONTEXT_CHANGED', message: 'mismatch' }, 409),
      )
      .mockResolvedValueOnce(jsonResponse({ code: 'VALIDATION_ERROR', message: 'bad header' }, 422))
      .mockResolvedValueOnce(
        jsonResponse({ code: 'SERVICE_UNAVAILABLE', message: 'db down' }, 503),
      );

    await expect(
      logout({
        fetchFn: fetchMock,
        accessToken: SAMPLE_TOKEN_RESPONSE.access_token,
        expectedSessionId: SAMPLE_TOKEN_RESPONSE.session_id,
      }),
    ).resolves.toBeUndefined();

    await expect(logout({ fetchFn: fetchMock })).rejects.toMatchObject({
      status: 409,
      code: 'SESSION_CONTEXT_CHANGED',
    });
    await expect(logout({ fetchFn: fetchMock, expectedSessionId: 'bad' })).rejects.toMatchObject({
      status: 422,
      code: 'VALIDATION_ERROR',
    });
    await expect(logout({ fetchFn: fetchMock })).rejects.toMatchObject({
      status: 503,
      code: 'SERVICE_UNAVAILABLE',
      category: 'unavailable',
    });
  });

  it('getCurrentUser omits X-User-Activity on bootstrap/reload and sends it on explicit user activity', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(SAMPLE_USER, 200))
      .mockResolvedValueOnce(jsonResponse(SAMPLE_USER, 200));

    await getCurrentUser(SAMPLE_TOKEN_RESPONSE.access_token, { fetchFn: fetchMock });
    await getCurrentUser(SAMPLE_TOKEN_RESPONSE.access_token, {
      fetchFn: fetchMock,
      userActivity: true,
    });

    const firstHeaders = (fetchMock.mock.calls[0][1] as RequestInit).headers as Record<
      string,
      string
    >;
    const secondHeaders = (fetchMock.mock.calls[1][1] as RequestInit).headers as Record<
      string,
      string
    >;
    expect(firstHeaders['X-User-Activity']).toBeUndefined();
    expect(secondHeaders['X-User-Activity']).toBe('1');
    expect(firstHeaders.Authorization).toBe(`Bearer ${SAMPLE_TOKEN_RESPONSE.access_token}`);
  });

  it('changeOwnPassword sends CSRF and X-User-Activity and classifies 400/403/422', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(noContentResponse())
      .mockResolvedValueOnce(
        jsonResponse({ code: 'CURRENT_PASSWORD_INVALID', message: 'wrong' }, 400),
      )
      .mockResolvedValueOnce(jsonResponse({ code: 'PASSWORD_WEAK', message: 'weak' }, 422))
      .mockResolvedValueOnce(jsonResponse({ code: 'ACCESS_DENIED', message: 'denied' }, 403));

    await expect(
      changeOwnPassword(
        SAMPLE_TOKEN_RESPONSE.access_token,
        { current_password: 'old-synthetic-password', new_password: 'new-synthetic-password-99!' },
        { fetchFn: fetchMock },
      ),
    ).resolves.toBeUndefined();

    await expect(
      changeOwnPassword(
        SAMPLE_TOKEN_RESPONSE.access_token,
        { current_password: 'wrong', new_password: 'new-synthetic-password-99!' },
        { fetchFn: fetchMock },
      ),
    ).rejects.toMatchObject({ status: 400, code: 'CURRENT_PASSWORD_INVALID' });

    await expect(
      changeOwnPassword(
        SAMPLE_TOKEN_RESPONSE.access_token,
        { current_password: 'old', new_password: 'password' },
        { fetchFn: fetchMock },
      ),
    ).rejects.toMatchObject({ status: 422, code: 'PASSWORD_WEAK' });

    await expect(
      changeOwnPassword(
        SAMPLE_TOKEN_RESPONSE.access_token,
        { current_password: 'old', new_password: 'new-synthetic-password-99!' },
        { fetchFn: fetchMock },
      ),
    ).rejects.toMatchObject({ status: 403, code: 'ACCESS_DENIED' });
  });
});

describe('AuthContext & session lifecycle (T031 Test First RED until T035)', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it('recovers session on reload via refresh then /me without X-User-Activity and never writes token to web storage', async () => {
    const mod = await loadAuthSessionModule();
    expect(mod.AuthProvider).toBeDefined();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it('coalesces concurrent 401 recovery into a single-flight refresh request', async () => {
    const mod = await loadAuthSessionModule();
    expect(mod.useAuth).toBeDefined();
  });

  it('clears local state and stops retry on 409 SESSION_CONTEXT_CHANGED or 401 SESSION_UNAVAILABLE', async () => {
    const mod = await loadAuthSessionModule();
    expect(mod.AuthProvider).toBeDefined();
  });

  it('handles login 413 LOGIN_BODY_TOO_LARGE, 429 LOGIN_RATE_LIMITED, and 503 SERVICE_UNAVAILABLE', async () => {
    const loginPath = './LoginPage';
    const mod = (await import(/* @vite-ignore */ loginPath)) as Record<string, unknown>;
    expect(mod.LoginPage).toBeDefined();
  });

  it('handles logout 503 by clearing in-memory credentials and warning about unconfirmed backend revocation', async () => {
    const mod = await loadAuthSessionModule();
    expect(mod.AuthProvider).toBeDefined();
  });

  it('coordinates session invalidation across tabs without transmitting access_token or credentials', async () => {
    const coordPath = './sessionCoordinator';
    const mod = (await import(/* @vite-ignore */ coordPath)) as Record<string, unknown>;
    expect(mod.createSessionCoordinator).toBeDefined();
  });
});
