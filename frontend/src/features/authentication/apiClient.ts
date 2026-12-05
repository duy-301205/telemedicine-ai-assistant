export type Role = 'ADMIN' | 'DOCTOR' | 'STAFF';
export type UserStatus = 'ACTIVE' | 'LOCKED';

export interface User {
  id: string;
  email: string;
  display_name: string;
  role: Role;
  status: UserStatus;
  must_change_password: boolean;
}

export interface TokenResponse {
  session_id: string;
  access_token: string;
  token_type: 'Bearer';
  expires_in: number;
  must_change_password: boolean;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface AdminCreateUserRequest {
  email: string;
  display_name: string;
  role: Role;
  temporary_password: string;
}

export interface AdminUpdateUserRequest {
  display_name?: string;
  role?: Role;
}

export interface AdminResetPasswordRequest {
  temporary_password: string;
}

export type AuditAction =
  | 'LOGIN'
  | 'LOGIN_RATE_LIMITED'
  | 'REFRESH'
  | 'LOGOUT'
  | 'SESSION_REVOKED'
  | 'PASSWORD_CHANGED'
  | 'PASSWORD_RESET'
  | 'BOOTSTRAP'
  | 'USER_CREATED'
  | 'USER_UPDATED'
  | 'ROLE_CHANGED'
  | 'USER_LOCKED'
  | 'USER_UNLOCKED'
  | 'ACCESS_DENIED'
  | 'CASE_CREATED'
  | 'CASE_ACCESS_GRANTED'
  | 'CASE_ACCESS_REVOKED';

export type AuditOutcome = 'SUCCESS' | 'FAILURE' | 'DENIED';

export interface AuditActor {
  kind: 'USER' | 'OPERATOR' | 'SYSTEM';
  id: string | null;
  operator_ref: string | null;
}

export interface AuditTarget {
  kind: 'USER';
  id: string;
}

export interface AuditRecord {
  id: string;
  actor: AuditActor | null;
  target: AuditTarget | null;
  action: AuditAction;
  timestamp: string;
  outcome: AuditOutcome;
}

export interface PaginatedResponse<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}

export type UserPage = PaginatedResponse<User>;
export type AuditPage = PaginatedResponse<AuditRecord>;

export interface PaginationParams {
  page?: number;
  page_size?: number;
}

export type ApiErrorCode =
  | 'INVALID_CREDENTIALS'
  | 'LOGIN_RATE_LIMITED'
  | 'LOGIN_BODY_TOO_LARGE'
  | 'SESSION_UNAVAILABLE'
  | 'SESSION_CONTEXT_CHANGED'
  | 'AUTHENTICATION_REQUIRED'
  | 'ACCESS_DENIED'
  | 'PASSWORD_CHANGE_REQUIRED'
  | 'CSRF_REJECTED'
  | 'CURRENT_PASSWORD_INVALID'
  | 'PASSWORD_WEAK'
  | 'EMAIL_ALREADY_EXISTS'
  | 'USER_NOT_FOUND'
  | 'LAST_ACTIVE_ADMIN'
  | 'VALIDATION_ERROR'
  | 'SERVICE_UNAVAILABLE';

export type ApiErrorCategory =
  | 'authentication'
  | 'forbidden'
  | 'password_change_required'
  | 'csrf'
  | 'rate_limited'
  | 'payload_too_large'
  | 'validation'
  | 'conflict'
  | 'not_found'
  | 'unavailable'
  | 'network'
  | 'timeout'
  | 'invalid_response'
  | 'unknown';

export type ApiErrorKind = 'http' | 'network' | 'timeout' | 'invalid_response';

export interface ApiClientRequestOptions {
  fetchFn?: typeof fetch;
  timeoutMs?: number;
  signal?: AbortSignal;
}

export interface ActivityRequestOptions extends ApiClientRequestOptions {
  userActivity?: boolean;
}

export interface SessionContextRequestOptions extends ApiClientRequestOptions {
  expectedSessionId?: string;
}

export interface LogoutRequestOptions extends SessionContextRequestOptions {
  accessToken?: string;
}

export const DEFAULT_API_TIMEOUT_MS = 10_000;

interface ErrorPayload {
  code: string;
  message: string;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isErrorPayload(value: unknown): value is ErrorPayload {
  return (
    isPlainObject(value) &&
    typeof value.code === 'string' &&
    value.code.length > 0 &&
    typeof value.message === 'string'
  );
}

function parseRetryAfterSeconds(headerValue: string | null): number | undefined {
  if (!headerValue) {
    return undefined;
  }
  const trimmed = headerValue.trim();
  if (!/^\d+$/.test(trimmed)) {
    return undefined;
  }
  const parsed = Number.parseInt(trimmed, 10);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : undefined;
}

export function classifyApiError(status: number, code?: string): ApiErrorCategory {
  if (code === 'PASSWORD_CHANGE_REQUIRED') {
    return 'password_change_required';
  }
  if (code === 'CSRF_REJECTED') {
    return 'csrf';
  }
  if (code === 'ACCESS_DENIED') {
    return 'forbidden';
  }
  if (
    code === 'AUTHENTICATION_REQUIRED' ||
    code === 'SESSION_UNAVAILABLE' ||
    code === 'INVALID_CREDENTIALS'
  ) {
    return 'authentication';
  }
  if (code === 'LOGIN_RATE_LIMITED' || status === 429) {
    return 'rate_limited';
  }
  if (code === 'LOGIN_BODY_TOO_LARGE' || status === 413) {
    return 'payload_too_large';
  }
  if (
    code === 'VALIDATION_ERROR' ||
    code === 'PASSWORD_WEAK' ||
    code === 'CURRENT_PASSWORD_INVALID' ||
    status === 400 ||
    status === 422
  ) {
    return 'validation';
  }
  if (
    code === 'SESSION_CONTEXT_CHANGED' ||
    code === 'EMAIL_ALREADY_EXISTS' ||
    code === 'LAST_ACTIVE_ADMIN' ||
    status === 409
  ) {
    return 'conflict';
  }
  if (code === 'USER_NOT_FOUND' || status === 404) {
    return 'not_found';
  }
  if (code === 'SERVICE_UNAVAILABLE' || status === 503 || status >= 500) {
    return 'unavailable';
  }
  if (status === 401) {
    return 'authentication';
  }
  if (status === 403) {
    return 'forbidden';
  }
  return 'unknown';
}

/**
 * Typed error representing HTTP contract errors as well as network, timeout,
 * and malformed-payload failures from the authentication and user APIs.
 */
export class ApiClientError extends Error {
  readonly kind: ApiErrorKind;
  readonly category: ApiErrorCategory;
  readonly status?: number;
  readonly code?: string;
  readonly retryAfterSeconds?: number;

  constructor(params: {
    message: string;
    kind: ApiErrorKind;
    category: ApiErrorCategory;
    status?: number;
    code?: string;
    retryAfterSeconds?: number;
  }) {
    super(params.message);
    this.name = 'ApiClientError';
    this.kind = params.kind;
    this.category = params.category;
    this.status = params.status;
    this.code = params.code;
    this.retryAfterSeconds = params.retryAfterSeconds;
  }
}

interface InternalRequestConfig extends ApiClientRequestOptions {
  method: 'GET' | 'POST' | 'PATCH';
  path: string;
  accessToken?: string;
  csrf?: boolean;
  userActivity?: boolean;
  expectedSessionId?: string;
  body?: unknown;
  expectNoContent?: boolean;
}

async function requestJson<T>(config: InternalRequestConfig): Promise<T> {
  const fetchFn = config.fetchFn ?? globalThis.fetch;
  const timeoutMs = config.timeoutMs ?? DEFAULT_API_TIMEOUT_MS;
  const controller = new AbortController();
  let didTimeout = false;

  const onExternalAbort = () => {
    controller.abort();
  };
  if (config.signal) {
    if (config.signal.aborted) {
      controller.abort();
    } else {
      config.signal.addEventListener('abort', onExternalAbort, { once: true });
    }
  }

  const timerId = globalThis.setTimeout(() => {
    didTimeout = true;
    controller.abort();
  }, timeoutMs);

  const headers: Record<string, string> = {
    Accept: 'application/json',
  };
  if (config.csrf) {
    headers['X-CSRF-Protection'] = '1';
  }
  if (config.accessToken !== undefined) {
    headers.Authorization = `Bearer ${config.accessToken}`;
  }
  if (config.userActivity) {
    headers['X-User-Activity'] = '1';
  }
  if (config.expectedSessionId !== undefined) {
    headers['X-Expected-Session'] = config.expectedSessionId;
  }

  let bodyString: string | undefined;
  if (config.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    bodyString = JSON.stringify(config.body);
  }

  try {
    let response: Response;
    try {
      response = await fetchFn(config.path, {
        method: config.method,
        credentials: 'same-origin',
        cache: 'no-store',
        headers,
        body: bodyString,
        signal: controller.signal,
      });
    } catch (error: unknown) {
      const isAbort = error instanceof DOMException && error.name === 'AbortError';
      if (didTimeout || isAbort) {
        throw new ApiClientError({
          message: didTimeout ? 'Request timed out' : 'Request aborted',
          kind: 'timeout',
          category: 'timeout',
        });
      }
      throw new ApiClientError({
        message: 'Network error while contacting server',
        kind: 'network',
        category: 'network',
      });
    }

    if (response.status === 204 && config.expectNoContent) {
      return undefined as T;
    }

    let parsedBody: unknown;
    try {
      parsedBody = await response.json();
    } catch {
      throw new ApiClientError({
        message: 'Invalid JSON response from server',
        kind: 'invalid_response',
        category: response.status >= 500 ? 'unavailable' : 'invalid_response',
        status: response.status,
      });
    }

    if (!response.ok) {
      const retryAfterSeconds =
        response.status === 429
          ? parseRetryAfterSeconds(response.headers.get('Retry-After'))
          : undefined;

      if (isErrorPayload(parsedBody)) {
        throw new ApiClientError({
          message: parsedBody.message,
          kind: 'http',
          category: classifyApiError(response.status, parsedBody.code),
          status: response.status,
          code: parsedBody.code,
          retryAfterSeconds,
        });
      }

      throw new ApiClientError({
        message: `Request failed with status ${response.status}`,
        kind: 'invalid_response',
        category: classifyApiError(response.status),
        status: response.status,
        retryAfterSeconds,
      });
    }

    return parsedBody as T;
  } finally {
    globalThis.clearTimeout(timerId);
    if (config.signal) {
      config.signal.removeEventListener('abort', onExternalAbort);
    }
  }
}

function buildPaginationQuery(params?: PaginationParams): string {
  if (!params) {
    return '';
  }
  const search = new URLSearchParams();
  if (params.page !== undefined) {
    search.set('page', String(params.page));
  }
  if (params.page_size !== undefined) {
    search.set('page_size', String(params.page_size));
  }
  const qs = search.toString();
  return qs ? `?${qs}` : '';
}

export function login(
  payload: LoginRequest,
  options: ApiClientRequestOptions = {},
): Promise<TokenResponse> {
  return requestJson<TokenResponse>({
    ...options,
    method: 'POST',
    path: '/api/auth/login',
    csrf: true,
    body: payload,
  });
}

export function refreshSession(options: SessionContextRequestOptions = {}): Promise<TokenResponse> {
  return requestJson<TokenResponse>({
    ...options,
    method: 'POST',
    path: '/api/auth/refresh',
    csrf: true,
    expectedSessionId: options.expectedSessionId,
  });
}

export function logout(options: LogoutRequestOptions = {}): Promise<void> {
  return requestJson<void>({
    ...options,
    method: 'POST',
    path: '/api/auth/logout',
    csrf: true,
    accessToken: options.accessToken,
    expectedSessionId: options.expectedSessionId,
    expectNoContent: true,
  });
}

export function getCurrentUser(
  accessToken: string,
  options: ActivityRequestOptions = {},
): Promise<User> {
  return requestJson<User>({
    ...options,
    method: 'GET',
    path: '/api/auth/me',
    accessToken,
    userActivity: options.userActivity,
  });
}

export function changeOwnPassword(
  accessToken: string,
  payload: ChangePasswordRequest,
  options: ActivityRequestOptions = {},
): Promise<void> {
  return requestJson<void>({
    ...options,
    method: 'POST',
    path: '/api/auth/change-password',
    csrf: true,
    accessToken,
    userActivity: options.userActivity ?? true,
    body: payload,
    expectNoContent: true,
  });
}

export function listUsers(
  accessToken: string,
  params?: PaginationParams,
  options: ActivityRequestOptions = {},
): Promise<UserPage> {
  return requestJson<UserPage>({
    ...options,
    method: 'GET',
    path: `/api/admin/users${buildPaginationQuery(params)}`,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function createUser(
  accessToken: string,
  payload: AdminCreateUserRequest,
  options: ActivityRequestOptions = {},
): Promise<User> {
  return requestJson<User>({
    ...options,
    method: 'POST',
    path: '/api/admin/users',
    csrf: true,
    accessToken,
    userActivity: options.userActivity ?? true,
    body: payload,
  });
}

export function getUser(
  accessToken: string,
  userId: string,
  options: ActivityRequestOptions = {},
): Promise<User> {
  return requestJson<User>({
    ...options,
    method: 'GET',
    path: `/api/admin/users/${encodeURIComponent(userId)}`,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function updateUser(
  accessToken: string,
  userId: string,
  payload: AdminUpdateUserRequest,
  options: ActivityRequestOptions = {},
): Promise<User> {
  return requestJson<User>({
    ...options,
    method: 'PATCH',
    path: `/api/admin/users/${encodeURIComponent(userId)}`,
    csrf: true,
    accessToken,
    userActivity: options.userActivity ?? true,
    body: payload,
  });
}

export function lockUser(
  accessToken: string,
  userId: string,
  options: ActivityRequestOptions = {},
): Promise<User> {
  return requestJson<User>({
    ...options,
    method: 'POST',
    path: `/api/admin/users/${encodeURIComponent(userId)}/lock`,
    csrf: true,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function unlockUser(
  accessToken: string,
  userId: string,
  options: ActivityRequestOptions = {},
): Promise<User> {
  return requestJson<User>({
    ...options,
    method: 'POST',
    path: `/api/admin/users/${encodeURIComponent(userId)}/unlock`,
    csrf: true,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function resetUserPassword(
  accessToken: string,
  userId: string,
  payload: AdminResetPasswordRequest,
  options: ActivityRequestOptions = {},
): Promise<void> {
  return requestJson<void>({
    ...options,
    method: 'POST',
    path: `/api/admin/users/${encodeURIComponent(userId)}/reset-password`,
    csrf: true,
    accessToken,
    userActivity: options.userActivity ?? true,
    body: payload,
    expectNoContent: true,
  });
}

export function listAuditLogs(
  accessToken: string,
  params?: PaginationParams,
  options: ActivityRequestOptions = {},
): Promise<AuditPage> {
  return requestJson<AuditPage>({
    ...options,
    method: 'GET',
    path: `/api/admin/audit-logs${buildPaginationQuery(params)}`,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}
