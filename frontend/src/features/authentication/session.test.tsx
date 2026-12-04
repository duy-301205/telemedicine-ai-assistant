import { StrictMode } from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from './AuthContext';
import { useAuth } from './useAuth';
import { LoginPage } from './LoginPage';
import { createSessionCoordinator } from './sessionCoordinator';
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

describe('AuthContext & session lifecycle (T035)', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  it('recovers session on reload via refresh then /me without X-User-Activity and never writes token to web storage', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(SAMPLE_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        const headers = (init?.headers ?? {}) as Record<string, string>;
        expect(headers['X-User-Activity']).toBeUndefined();
        return jsonResponse(SAMPLE_USER, 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    function Probe() {
      const { status, user } = useAuth();
      return (
        <div>
          <span data-testid="auth-status">{status}</span>
          <span data-testid="auth-email">{user?.email ?? 'none'}</span>
        </div>
      );
    }

    render(
      <AuthProvider fetchFn={fetchMock}>
        <Probe />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('authenticated');
    });
    expect(screen.getByTestId('auth-email')).toHaveTextContent(SAMPLE_USER.email);
    expect(JSON.stringify(localStorage)).not.toContain(SAMPLE_TOKEN_RESPONSE.access_token);
    expect(JSON.stringify(sessionStorage)).not.toContain(SAMPLE_TOKEN_RESPONSE.access_token);
  });

  it('coalesces concurrent 401 recovery into a single-flight refresh request', async () => {
    const refreshedToken: TokenResponse = {
      ...SAMPLE_TOKEN_RESPONSE,
      access_token: 'refreshed-access-jwt',
    };
    let refreshCalls = 0;
    const fetchMock = vi.fn(async (input: URL | RequestInfo, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/login') {
        return jsonResponse(SAMPLE_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(SAMPLE_USER, 200);
      }
      if (url === '/api/auth/refresh') {
        refreshCalls += 1;
        const headers = (init?.headers ?? {}) as Record<string, string>;
        expect(headers['X-Expected-Session']).toBe(SAMPLE_TOKEN_RESPONSE.session_id);
        return jsonResponse(refreshedToken, 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    let authApi: ReturnType<typeof useAuth> | null = null;
    function Probe() {
      authApi = useAuth();
      return <span data-testid="status">{authApi.status}</span>;
    }

    render(
      <AuthProvider fetchFn={fetchMock} skipInitialRestore>
        <Probe />
      </AuthProvider>,
    );

    await act(async () => {
      await authApi!.loginUser(SAMPLE_USER.email, 'synthetic-password');
    });

    let attemptsA = 0;
    let attemptsB = 0;
    const [resA, resB] = await act(async () =>
      Promise.all([
        authApi!.authorizedRequest(async (token) => {
          attemptsA += 1;
          if (attemptsA === 1) {
            throw new ApiClientError({
              message: 'expired',
              kind: 'http',
              category: 'authentication',
              status: 401,
              code: 'AUTHENTICATION_REQUIRED',
            });
          }
          return token;
        }),
        authApi!.authorizedRequest(async (token) => {
          attemptsB += 1;
          if (attemptsB === 1) {
            throw new ApiClientError({
              message: 'expired',
              kind: 'http',
              category: 'authentication',
              status: 401,
              code: 'AUTHENTICATION_REQUIRED',
            });
          }
          return token;
        }),
      ]),
    );

    expect(refreshCalls).toBe(1);
    expect(resA).toBe('refreshed-access-jwt');
    expect(resB).toBe('refreshed-access-jwt');
  });

  it('clears local state and stops retry on 409 SESSION_CONTEXT_CHANGED or 401 SESSION_UNAVAILABLE', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/login') {
        return jsonResponse(SAMPLE_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(SAMPLE_USER, 200);
      }
      if (url === '/api/auth/refresh') {
        return jsonResponse({ code: 'SESSION_CONTEXT_CHANGED', message: 'changed' }, 409);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    let authApi: ReturnType<typeof useAuth> | null = null;
    function Probe() {
      authApi = useAuth();
      return (
        <div>
          <span data-testid="status">{authApi.status}</span>
          <span data-testid="expired">{String(authApi.sessionExpired)}</span>
        </div>
      );
    }

    render(
      <AuthProvider fetchFn={fetchMock} skipInitialRestore>
        <Probe />
      </AuthProvider>,
    );

    await act(async () => {
      await authApi!.loginUser(SAMPLE_USER.email, 'synthetic-password');
    });

    const refreshed = await act(async () => authApi!.refreshAccessToken());
    expect(refreshed).toBeNull();
    expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated');
    expect(screen.getByTestId('expired')).toHaveTextContent('true');
  });

  it('handles login 413 LOGIN_BODY_TOO_LARGE, 429 LOGIN_RATE_LIMITED, and 503 SERVICE_UNAVAILABLE', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({ code: 'LOGIN_BODY_TOO_LARGE', message: 'too large' }, 413),
      )
      .mockResolvedValueOnce(
        jsonResponse({ code: 'LOGIN_RATE_LIMITED', message: 'rate limited' }, 429, {
          'Retry-After': '45',
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({ code: 'SERVICE_UNAVAILABLE', message: 'unavailable' }, 503),
      );

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthProvider fetchFn={fetchMock} skipInitialRestore>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    const emailInput = screen.getByLabelText('Email');
    const passwordInput = screen.getByLabelText('Mật khẩu');
    const submitBtn = screen.getByRole('button', { name: 'Đăng nhập' });

    fireEvent.change(emailInput, { target: { value: 'doctor.test@example.com' } });
    fireEvent.change(passwordInput, { target: { value: '  raw-password-with-spaces  ' } });

    fireEvent.click(submitBtn);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('vượt quá kích thước');
    });

    fireEvent.click(submitBtn);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('45 giây');
    });

    fireEvent.click(submitBtn);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('tạm thời không khả dụng');
    });

    // Verify raw password was sent without trimming
    const firstBody = JSON.parse((fetchMock.mock.calls[0][1] as RequestInit).body as string);
    expect(firstBody.password).toBe('  raw-password-with-spaces  ');
  });

  it('handles logout 503 by clearing in-memory credentials, warning user, and blocking auto-restore on reload', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/login') {
        return jsonResponse(SAMPLE_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(SAMPLE_USER, 200);
      }
      if (url === '/api/auth/logout') {
        return jsonResponse({ code: 'SERVICE_UNAVAILABLE', message: 'db down' }, 503);
      }
      if (url === '/api/auth/refresh') {
        throw new Error('Auto-refresh must not run while logout is unconfirmed');
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    let authApi: ReturnType<typeof useAuth> | null = null;
    function Probe() {
      authApi = useAuth();
      return (
        <div>
          <span data-testid="status">{authApi.status}</span>
          <span data-testid="warning">{authApi.logoutWarning ?? 'none'}</span>
        </div>
      );
    }

    const { unmount } = render(
      <AuthProvider fetchFn={fetchMock} skipInitialRestore>
        <Probe />
      </AuthProvider>,
    );

    await act(async () => {
      await authApi!.loginUser(SAMPLE_USER.email, 'synthetic-password');
    });
    expect(screen.getByTestId('status')).toHaveTextContent('authenticated');

    await act(async () => {
      await authApi!.logoutUser();
    });
    expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated');
    expect(screen.getByTestId('warning')).not.toHaveTextContent('none');

    unmount();

    // Simulate reload: refresh must NOT be called because logout is unconfirmed
    render(
      <AuthProvider fetchFn={fetchMock}>
        <Probe />
      </AuthProvider>,
    );
    expect(screen.getByTestId('status')).toHaveTextContent('unauthenticated');
  });

  it('coordinates session invalidation across tabs without transmitting access_token or credentials', async () => {
    const channelName = `test-auth-channel-${Date.now()}`;
    const coord1 = createSessionCoordinator({ channelName });
    const coord2 = createSessionCoordinator({ channelName });
    const received: unknown[] = [];

    const unsubscribe = coord2.subscribe((event) => {
      received.push(event);
    });

    coord1.broadcast({
      type: 'SESSION_LOGGED_OUT',
      sessionId: SAMPLE_TOKEN_RESPONSE.session_id,
      confirmed: true,
    });

    await waitFor(() => {
      expect(received).toHaveLength(1);
    });
    const serialized = JSON.stringify(received[0]);
    expect(serialized).not.toContain('access_token');
    expect(serialized).not.toContain('password');
    expect(serialized).not.toContain('refresh_token');

    unsubscribe();
    coord1.close();
    coord2.close();
  });

  it('revokes matching-session tabs on SESSION_REVOKED without affecting unrelated sessions (LOW-01)', async () => {
    const channelName = `test-revoke-channel-${Date.now()}`;
    const coord1 = createSessionCoordinator({ channelName });
    const coord2 = createSessionCoordinator({ channelName });
    const coord3 = createSessionCoordinator({ channelName });

    const otherToken: TokenResponse = {
      ...SAMPLE_TOKEN_RESPONSE,
      session_id: '99999999-9999-4999-8999-999999999999',
    };

    const makeFetchFor = (tokenResp: TokenResponse) =>
      vi.fn(async (input: URL | RequestInfo) => {
        const url = typeof input === 'string' ? input : input.toString();
        if (url === '/api/auth/login') {
          return jsonResponse(tokenResp, 200);
        }
        if (url === '/api/auth/me') {
          return jsonResponse(SAMPLE_USER, 200);
        }
        throw new Error(`Unexpected URL: ${url}`);
      });

    let tab1Auth: ReturnType<typeof useAuth> | null = null;
    let tab2Auth: ReturnType<typeof useAuth> | null = null;
    let tab3Auth: ReturnType<typeof useAuth> | null = null;
    function Probe({
      label,
      onReady,
    }: {
      label: string;
      onReady?: (api: ReturnType<typeof useAuth>) => void;
    }) {
      const api = useAuth();
      onReady?.(api);
      return (
        <div>
          <span data-testid={`${label}-status`}>{api.status}</span>
          <span data-testid={`${label}-expired`}>{String(api.sessionExpired)}</span>
        </div>
      );
    }

    render(
      <>
        <AuthProvider
          fetchFn={makeFetchFor(SAMPLE_TOKEN_RESPONSE)}
          coordinator={coord1}
          skipInitialRestore
        >
          <Probe
            label="tab1"
            onReady={(api) => {
              tab1Auth = api;
            }}
          />
        </AuthProvider>
        <AuthProvider
          fetchFn={makeFetchFor(SAMPLE_TOKEN_RESPONSE)}
          coordinator={coord2}
          skipInitialRestore
        >
          <Probe
            label="tab2b"
            onReady={(api) => {
              tab2Auth = api;
            }}
          />
        </AuthProvider>
        <AuthProvider fetchFn={makeFetchFor(otherToken)} coordinator={coord3} skipInitialRestore>
          <Probe
            label="tab3b"
            onReady={(api) => {
              tab3Auth = api;
            }}
          />
        </AuthProvider>
      </>,
    );

    await act(async () => {
      await tab1Auth!.loginUser(SAMPLE_USER.email, 'synthetic-password');
      await tab2Auth!.loginUser(SAMPLE_USER.email, 'synthetic-password');
      await tab3Auth!.loginUser(SAMPLE_USER.email, 'synthetic-password');
    });

    expect(screen.getByTestId('tab2b-status')).toHaveTextContent('authenticated');
    expect(screen.getByTestId('tab3b-status')).toHaveTextContent('authenticated');

    act(() => {
      tab1Auth!.clearLocalSession({ expired: true, broadcastRevoked: true });
    });

    await waitFor(() => {
      expect(screen.getByTestId('tab2b-status')).toHaveTextContent('unauthenticated');
      expect(screen.getByTestId('tab2b-expired')).toHaveTextContent('true');
    });
    expect(screen.getByTestId('tab3b-status')).toHaveTextContent('authenticated');

    coord1.close();
    coord2.close();
    coord3.close();
  });

  it('surfaces error and cleans up local state when login 200 is followed by /me 503 or network error (LOW-02)', async () => {
    let mode: '503' | 'network' = '503';
    let logoutCalled = 0;
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/login') {
        return jsonResponse(SAMPLE_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        if (mode === '503') {
          return jsonResponse({ code: 'SERVICE_UNAVAILABLE', message: 'db down' }, 503);
        }
        throw new TypeError('Failed to fetch');
      }
      if (url === '/api/auth/logout') {
        logoutCalled += 1;
        return noContentResponse();
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AuthProvider fetchFn={fetchMock} skipInitialRestore>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: SAMPLE_USER.email } });
    fireEvent.change(screen.getByLabelText('Mật khẩu'), {
      target: { value: 'synthetic-password' },
    });

    fireEvent.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('tạm thời không khả dụng');
    });
    expect(logoutCalled).toBe(1);

    mode = 'network';
    fireEvent.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('tạm thời không khả dụng');
    });
    expect(logoutCalled).toBe(2);
  });

  it('keeps BroadcastChannel active after React StrictMode remount', async () => {
    const channelName = `test-strict-channel-${Date.now()}`;
    const coord = createSessionCoordinator({ channelName });
    const received: unknown[] = [];

    function Probe() {
      return <span>strict</span>;
    }

    render(
      <StrictMode>
        <AuthProvider coordinator={coord} skipInitialRestore>
          <Probe />
        </AuthProvider>
      </StrictMode>,
    );

    const external = createSessionCoordinator({ channelName });
    const unsub = external.subscribe((ev) => received.push(ev));
    coord.broadcast({ type: 'SESSION_REVOKED', sessionId: SAMPLE_TOKEN_RESPONSE.session_id });

    await waitFor(() => {
      expect(received).toHaveLength(1);
    });
    unsub();
    external.close();
    coord.close();
  });
});
