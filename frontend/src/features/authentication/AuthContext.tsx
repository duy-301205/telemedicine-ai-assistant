import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  ApiClientError,
  getCurrentUser,
  login,
  logout,
  refreshSession,
  type TokenResponse,
  type User,
} from './apiClient';
import { createSessionCoordinator, type SessionCoordinator } from './sessionCoordinator';
import { AuthContext, type AuthContextValue, type AuthStatus } from './useAuth';

export interface AuthProviderProps {
  children: ReactNode;
  fetchFn?: typeof fetch;
  coordinator?: SessionCoordinator;
  skipInitialRestore?: boolean;
}

export function AuthProvider({
  children,
  fetchFn,
  coordinator: externalCoordinator,
  skipInitialRestore = false,
}: AuthProviderProps) {
  const [coordinator] = useState<SessionCoordinator>(
    () => externalCoordinator ?? createSessionCoordinator(),
  );
  const ownsCoordinator = externalCoordinator === undefined;
  const [initialUnconfirmedLogout] = useState(
    () => !skipInitialRestore && coordinator.hasUnconfirmedLogout(),
  );

  const [status, setStatus] = useState<AuthStatus>(() =>
    skipInitialRestore || initialUnconfirmedLogout ? 'unauthenticated' : 'restoring',
  );
  const [user, setUser] = useState<User | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [logoutWarning, setLogoutWarning] = useState<string | null>(() =>
    initialUnconfirmedLogout
      ? 'Phiên trước chưa xác nhận được đăng xuất ở máy chủ. Vui lòng đăng nhập lại hoặc thử đăng xuất lại.'
      : null,
  );

  // Access token is kept strictly in memory (never in localStorage or sessionStorage).
  const accessTokenRef = useRef<string | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  const sessionEpochRef = useRef(0);
  const inFlightRefreshRef = useRef<Promise<TokenResponse | null> | null>(null);

  useEffect(() => {
    return () => {
      if (ownsCoordinator) {
        coordinator.close();
      }
    };
  }, [coordinator, ownsCoordinator]);

  const clearLocalSession = useCallback(
    (options?: { expired?: boolean; warning?: string | null; broadcastRevoked?: boolean }) => {
      const previousSessionId = sessionIdRef.current ?? undefined;
      sessionEpochRef.current += 1;
      accessTokenRef.current = null;
      sessionIdRef.current = null;
      inFlightRefreshRef.current = null;
      setUser(null);
      setSessionId(null);
      setStatus('unauthenticated');
      setSessionExpired(Boolean(options?.expired));
      setLogoutWarning(options?.warning ?? null);
      if (options?.broadcastRevoked) {
        coordinator.broadcast({
          type: 'SESSION_REVOKED',
          sessionId: previousSessionId,
        });
      }
    },
    [coordinator],
  );

  useEffect(() => {
    return coordinator.subscribe((event) => {
      if (event.type === 'SESSION_LOGGED_OUT') {
        if (
          event.sessionId !== undefined &&
          sessionIdRef.current !== null &&
          sessionIdRef.current !== event.sessionId
        ) {
          return;
        }
        clearLocalSession({
          warning: event.confirmed
            ? null
            : 'Phiên đã bị xóa trên trình duyệt, nhưng chưa xác nhận được thu hồi ở máy chủ.',
        });
      } else if (event.type === 'SESSION_REVOKED') {
        if (sessionIdRef.current === null) {
          return;
        }
        if (event.sessionId !== undefined && sessionIdRef.current !== event.sessionId) {
          return;
        }
        clearLocalSession({ expired: true });
      } else if (event.type === 'SESSION_CHANGED') {
        if (sessionIdRef.current !== null && sessionIdRef.current !== event.sessionId) {
          clearLocalSession({ expired: true });
        }
      }
    });
  }, [coordinator, clearLocalSession]);

  const applyTokenAndLoadUser = useCallback(
    async (
      token: TokenResponse,
      expectedEpoch: number,
      options?: { rethrowOnError?: boolean },
    ): Promise<void> => {
      if (sessionEpochRef.current !== expectedEpoch) {
        return;
      }

      accessTokenRef.current = token.access_token;
      sessionIdRef.current = token.session_id;
      setSessionId(token.session_id);
      setSessionExpired(false);
      setLogoutWarning(null);

      if (token.must_change_password) {
        setUser(null);
        setStatus('password_change_required');
        return;
      }

      try {
        const currentUser = await getCurrentUser(token.access_token, {
          fetchFn,
          userActivity: false,
        });
        if (sessionEpochRef.current !== expectedEpoch) {
          return;
        }
        setUser(currentUser);
        setStatus(currentUser.must_change_password ? 'password_change_required' : 'authenticated');
      } catch (error: unknown) {
        if (sessionEpochRef.current !== expectedEpoch) {
          return;
        }
        if (error instanceof ApiClientError && error.code === 'PASSWORD_CHANGE_REQUIRED') {
          setUser(null);
          setStatus('password_change_required');
          return;
        }
        clearLocalSession({
          expired: error instanceof ApiClientError && error.status === 401,
        });
        if (options?.rethrowOnError) {
          throw error;
        }
      }
    },
    [fetchFn, clearLocalSession],
  );

  const refreshAccessToken = useCallback(async (): Promise<TokenResponse | null> => {
    if (inFlightRefreshRef.current) {
      return inFlightRefreshRef.current;
    }

    const startEpoch = sessionEpochRef.current;
    const expectedSessionId = sessionIdRef.current ?? undefined;

    const promise = coordinator
      .runWithSessionLock(async () => {
        if (sessionEpochRef.current !== startEpoch) {
          return null;
        }

        try {
          const token = await refreshSession({
            fetchFn,
            expectedSessionId,
          });
          if (sessionEpochRef.current !== startEpoch) {
            return null;
          }
          accessTokenRef.current = token.access_token;
          sessionIdRef.current = token.session_id;
          setSessionId(token.session_id);
          if (token.must_change_password) {
            setUser(null);
            setStatus('password_change_required');
          }
          return token;
        } catch (error: unknown) {
          if (sessionEpochRef.current !== startEpoch) {
            return null;
          }
          const isSessionLoss =
            error instanceof ApiClientError &&
            (error.status === 401 || error.status === 409 || error.status === 422);
          clearLocalSession({
            expired: isSessionLoss && expectedSessionId !== undefined,
          });
          return null;
        }
      })
      .finally(() => {
        if (inFlightRefreshRef.current === promise) {
          inFlightRefreshRef.current = null;
        }
      });

    inFlightRefreshRef.current = promise;
    return promise;
  }, [coordinator, fetchFn, clearLocalSession]);

  useEffect(() => {
    if (skipInitialRestore || initialUnconfirmedLogout) {
      return;
    }

    const startEpoch = sessionEpochRef.current;
    let cancelled = false;

    void (async () => {
      const token = await refreshAccessToken();
      if (cancelled || !token || sessionEpochRef.current !== startEpoch) {
        return;
      }
      await applyTokenAndLoadUser(token, startEpoch);
    })();

    return () => {
      cancelled = true;
    };
  }, [skipInitialRestore, initialUnconfirmedLogout, refreshAccessToken, applyTokenAndLoadUser]);

  const loginUser = useCallback(
    async (email: string, password: string): Promise<TokenResponse> => {
      return coordinator.runWithSessionLock(async () => {
        const token = await login({ email, password }, { fetchFn });
        coordinator.setUnconfirmedLogout(false);
        sessionEpochRef.current += 1;
        const newEpoch = sessionEpochRef.current;
        try {
          await applyTokenAndLoadUser(token, newEpoch, { rethrowOnError: true });
        } catch (error: unknown) {
          try {
            await logout({
              fetchFn,
              accessToken: token.access_token,
              expectedSessionId: token.session_id,
            });
            coordinator.setUnconfirmedLogout(false);
          } catch {
            coordinator.setUnconfirmedLogout(true);
          }
          throw error;
        }
        coordinator.broadcast({
          type: 'SESSION_CHANGED',
          sessionId: token.session_id,
        });
        return token;
      });
    },
    [coordinator, fetchFn, applyTokenAndLoadUser],
  );

  const logoutUser = useCallback(async (): Promise<void> => {
    const previousToken = accessTokenRef.current ?? undefined;
    const previousSessionId = sessionIdRef.current ?? undefined;

    clearLocalSession();

    await coordinator.runWithSessionLock(async () => {
      try {
        await logout({
          fetchFn,
          accessToken: previousToken,
          expectedSessionId: previousSessionId,
        });
        coordinator.setUnconfirmedLogout(false);
        coordinator.broadcast({
          type: 'SESSION_LOGGED_OUT',
          sessionId: previousSessionId,
          confirmed: true,
        });
      } catch (error: unknown) {
        const isUnconfirmed =
          !(error instanceof ApiClientError) ||
          error.kind === 'network' ||
          error.kind === 'timeout' ||
          error.status === 503 ||
          error.status === 409;

        if (isUnconfirmed) {
          coordinator.setUnconfirmedLogout(true);
          setLogoutWarning(
            'Đã xóa phiên trên trình duyệt, nhưng chưa xác nhận được thu hồi ở máy chủ. Vui lòng thử lại hoặc đăng nhập lại.',
          );
          coordinator.broadcast({
            type: 'SESSION_LOGGED_OUT',
            sessionId: previousSessionId,
            confirmed: false,
          });
        }
      }
    });
  }, [coordinator, fetchFn, clearLocalSession]);

  const authorizedRequest = useCallback(
    async <T,>(requestFn: (accessToken: string) => Promise<T>): Promise<T> => {
      const currentToken = accessTokenRef.current;
      const originalSessionId = sessionIdRef.current;
      const startEpoch = sessionEpochRef.current;

      if (!currentToken) {
        throw new ApiClientError({
          message: 'Yêu cầu xác thực',
          kind: 'http',
          category: 'authentication',
          status: 401,
          code: 'AUTHENTICATION_REQUIRED',
        });
      }

      try {
        return await requestFn(currentToken);
      } catch (error: unknown) {
        if (error instanceof ApiClientError && error.code === 'PASSWORD_CHANGE_REQUIRED') {
          setUser(null);
          setStatus('password_change_required');
          throw error;
        }

        if (error instanceof ApiClientError && error.status === 401) {
          const refreshed = await refreshAccessToken();
          if (
            !refreshed ||
            sessionEpochRef.current !== startEpoch ||
            (originalSessionId !== null && refreshed.session_id !== originalSessionId)
          ) {
            clearLocalSession({ expired: true });
            throw error;
          }
          return await requestFn(refreshed.access_token);
        }

        throw error;
      }
    },
    [refreshAccessToken, clearLocalSession],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      sessionId,
      sessionExpired,
      logoutWarning,
      loginUser,
      logoutUser,
      refreshAccessToken,
      authorizedRequest,
      clearLocalSession,
    }),
    [
      status,
      user,
      sessionId,
      sessionExpired,
      logoutWarning,
      loginUser,
      logoutUser,
      refreshAccessToken,
      authorizedRequest,
      clearLocalSession,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
