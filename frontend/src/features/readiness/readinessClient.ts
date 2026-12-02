export const READINESS_ENDPOINT = '/api/health/ready';
export const READINESS_TIMEOUT_MS = 5000;

export interface ReadinessReadyPayload {
  status: 'ready';
}

export interface ReadinessNotReadyPayload {
  status: 'not_ready';
  code: 'DATABASE_UNAVAILABLE';
}

export type UnreachableReason = 'network_error' | 'timeout' | 'invalid_payload';

export type ReadinessCheckResult =
  | {
      state: 'ready';
      httpStatus: 200;
    }
  | {
      state: 'not_ready';
      code: 'DATABASE_UNAVAILABLE';
      httpStatus: 503;
    }
  | {
      state: 'service_unreachable';
      reason: UnreachableReason;
      httpStatus?: number;
    };

export interface CheckReadinessOptions {
  fetchFn?: typeof fetch;
  timeoutMs?: number;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function isReadyPayload(value: unknown): value is ReadinessReadyPayload {
  if (!isPlainObject(value)) {
    return false;
  }
  const keys = Object.keys(value);
  return keys.length === 1 && value.status === 'ready';
}

export function isNotReadyPayload(value: unknown): value is ReadinessNotReadyPayload {
  if (!isPlainObject(value)) {
    return false;
  }
  const keys = Object.keys(value);
  return keys.length === 2 && value.status === 'not_ready' && value.code === 'DATABASE_UNAVAILABLE';
}

/**
 * Calls GET /api/health/ready with no-store caching and a strict timeout,
 * distinguishing valid 200/503 contract responses from network/timeout/payload errors.
 */
export async function checkReadiness(
  options: CheckReadinessOptions = {},
): Promise<ReadinessCheckResult> {
  const fetchFn = options.fetchFn ?? globalThis.fetch;
  const timeoutMs = options.timeoutMs ?? READINESS_TIMEOUT_MS;

  const controller = new AbortController();
  let didTimeout = false;
  const timerId = globalThis.setTimeout(() => {
    didTimeout = true;
    controller.abort();
  }, timeoutMs);

  let response: Response;
  try {
    response = await fetchFn(READINESS_ENDPOINT, {
      method: 'GET',
      cache: 'no-store',
      headers: {
        Accept: 'application/json',
      },
      signal: controller.signal,
    });
  } catch (error: unknown) {
    const isAbort = error instanceof DOMException && error.name === 'AbortError';
    return {
      state: 'service_unreachable',
      reason: didTimeout || isAbort ? 'timeout' : 'network_error',
    };
  } finally {
    globalThis.clearTimeout(timerId);
  }

  let data: unknown;
  try {
    data = await response.json();
  } catch {
    return {
      state: 'service_unreachable',
      reason: 'invalid_payload',
      httpStatus: response.status,
    };
  }

  if (response.status === 200 && isReadyPayload(data)) {
    return {
      state: 'ready',
      httpStatus: 200,
    };
  }

  if (response.status === 503 && isNotReadyPayload(data)) {
    return {
      state: 'not_ready',
      code: 'DATABASE_UNAVAILABLE',
      httpStatus: 503,
    };
  }

  return {
    state: 'service_unreachable',
    reason: 'invalid_payload',
    httpStatus: response.status,
  };
}
