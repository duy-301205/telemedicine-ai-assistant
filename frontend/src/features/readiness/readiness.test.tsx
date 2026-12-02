import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ReadinessPanel } from './ReadinessPanel';
import { checkReadiness, READINESS_ENDPOINT, READINESS_TIMEOUT_MS } from './readinessClient';
import { INVALID_PAYLOADS, NOT_READY_PAYLOAD, READY_PAYLOAD } from './readiness.fixtures';

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
    },
  });
}

describe('readinessClient', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('returns ready on valid HTTP 200 response and sends no-store cache option', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(READY_PAYLOAD, 200));

    const result = await checkReadiness({ fetchFn: fetchMock });

    expect(result).toEqual({
      state: 'ready',
      httpStatus: 200,
    });
    expect(fetchMock).toHaveBeenCalledWith(
      READINESS_ENDPOINT,
      expect.objectContaining({
        method: 'GET',
        cache: 'no-store',
      }),
    );
  });

  it('returns not_ready on valid HTTP 503 DATABASE_UNAVAILABLE response', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(NOT_READY_PAYLOAD, 503));

    const result = await checkReadiness({ fetchFn: fetchMock });

    expect(result).toEqual({
      state: 'not_ready',
      code: 'DATABASE_UNAVAILABLE',
      httpStatus: 503,
    });
  });

  it.each([
    ['wrong status on 200', 200, INVALID_PAYLOADS.wrongStatus],
    ['extra property on 200', 200, INVALID_PAYLOADS.extraPropertyOnReady],
    ['missing code on 503', 503, INVALID_PAYLOADS.missingCodeOnNotReady],
    ['wrong code on 503', 503, INVALID_PAYLOADS.wrongCodeOnNotReady],
    ['extra property on 503', 503, INVALID_PAYLOADS.extraPropertyOnNotReady],
    ['null payload on 200', 200, INVALID_PAYLOADS.nullValue],
  ])('returns service_unreachable on invalid payload (%s)', async (_label, status, payload) => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(payload, status));

    const result = await checkReadiness({ fetchFn: fetchMock });

    expect(result).toEqual({
      state: 'service_unreachable',
      reason: 'invalid_payload',
      httpStatus: status,
    });
  });

  it('returns service_unreachable when response body is non-JSON (e.g. proxy error)', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      new Response('Bad Gateway', {
        status: 502,
        headers: { 'Content-Type': 'text/plain' },
      }),
    );

    const result = await checkReadiness({ fetchFn: fetchMock });

    expect(result).toEqual({
      state: 'service_unreachable',
      reason: 'invalid_payload',
      httpStatus: 502,
    });
  });

  it('returns service_unreachable on network error', async () => {
    const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError('Failed to fetch'));

    const result = await checkReadiness({ fetchFn: fetchMock });

    expect(result).toEqual({
      state: 'service_unreachable',
      reason: 'network_error',
    });
  });

  it('aborts and returns service_unreachable with timeout reason after timeoutMs', async () => {
    vi.useFakeTimers();

    const fetchMock = vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => {
          reject(new DOMException('Aborted', 'AbortError'));
        });
      });
    });

    const promise = checkReadiness({ fetchFn: fetchMock });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(READINESS_TIMEOUT_MS + 10);
    });
    const result = await promise;

    expect(result).toEqual({
      state: 'service_unreachable',
      reason: 'timeout',
    });
  });

  it('returns timeout when headers arrive in time but body resolves after timeoutMs', async () => {
    vi.useFakeTimers();

    let capturedSignal: AbortSignal | null | undefined;
    let resolveLateBody!: (value: unknown) => void;
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      capturedSignal = init?.signal;
      return {
        status: 200,
        json: () =>
          new Promise((resolve) => {
            resolveLateBody = resolve;
          }),
      } as unknown as Response;
    });

    const promise = checkReadiness({ fetchFn: fetchMock });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(READINESS_TIMEOUT_MS + 10);
    });
    const result = await promise;

    // Late body arrival must not affect outcome or cause unhandled issues
    resolveLateBody(READY_PAYLOAD);

    expect(capturedSignal?.aborted).toBe(true);
    expect(result).toEqual({
      state: 'service_unreachable',
      reason: 'timeout',
    });
  });

  it('returns timeout when response body hangs indefinitely after headers arrive', async () => {
    vi.useFakeTimers();

    const clearTimeoutSpy = vi.spyOn(globalThis, 'clearTimeout');
    let capturedSignal: AbortSignal | null | undefined;
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      capturedSignal = init?.signal;
      return {
        status: 200,
        json: () => new Promise(() => {}),
      } as unknown as Response;
    });

    const promise = checkReadiness({ fetchFn: fetchMock });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(READINESS_TIMEOUT_MS + 10);
    });
    const result = await promise;

    expect(capturedSignal?.aborted).toBe(true);
    expect(clearTimeoutSpy).toHaveBeenCalled();
    expect(result).toEqual({
      state: 'service_unreachable',
      reason: 'timeout',
    });
  });

  it('returns ready and clears timer when headers and body complete within timeoutMs', async () => {
    vi.useFakeTimers();

    const clearTimeoutSpy = vi.spyOn(globalThis, 'clearTimeout');
    let capturedSignal: AbortSignal | null | undefined;
    const fetchMock = vi.fn((_input: RequestInfo | URL, init?: RequestInit) => {
      capturedSignal = init?.signal;
      return new Promise<Response>((resolve) => {
        globalThis.setTimeout(() => {
          resolve({
            status: 200,
            json: () =>
              new Promise((resolveBody) => {
                globalThis.setTimeout(() => resolveBody(READY_PAYLOAD), 1500);
              }),
          } as unknown as Response);
        }, 1000);
      });
    });

    const promise = checkReadiness({ fetchFn: fetchMock });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2500);
    });
    const result = await promise;

    expect(capturedSignal?.aborted).toBe(false);
    expect(clearTimeoutSpy).toHaveBeenCalled();
    expect(result).toEqual({
      state: 'ready',
      httpStatus: 200,
    });
  });
});

describe('ReadinessPanel', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('shows initial state and transitions through checking -> ready', async () => {
    let resolveFetch!: (value: Response) => void;
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          resolveFetch = resolve;
        }),
    );

    render(<ReadinessPanel fetchFn={fetchMock} />);

    expect(screen.getByTestId('readiness-status')).toHaveTextContent('Chưa kiểm tra');

    fireEvent.click(screen.getByRole('button', { name: /kiểm tra/i }));
    expect(screen.getByTestId('readiness-status')).toHaveTextContent('Đang kiểm tra');
    expect(screen.getByRole('button', { name: /đang kiểm tra/i })).toBeDisabled();

    resolveFetch(jsonResponse(READY_PAYLOAD, 200));

    await waitFor(() => {
      expect(screen.getByTestId('readiness-status')).toHaveTextContent('Hệ thống sẵn sàng');
    });
  });

  it('clears previous ready state on re-check and distinguishes 503 from unreachable and recovers', async () => {
    let resolveSecond!: (value: Response) => void;
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(READY_PAYLOAD, 200))
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveSecond = resolve;
          }),
      )
      .mockResolvedValueOnce(jsonResponse(READY_PAYLOAD, 200));

    render(<ReadinessPanel fetchFn={fetchMock} />);

    // 1st check -> 200 ready
    fireEvent.click(screen.getByRole('button', { name: /kiểm tra/i }));
    await waitFor(() => {
      expect(screen.getByTestId('readiness-status')).toHaveTextContent('Hệ thống sẵn sàng');
    });

    // 2nd check -> loading must clear stale ready state, then 503 not_ready
    fireEvent.click(screen.getByRole('button', { name: /kiểm tra lại/i }));
    expect(screen.getByTestId('readiness-status')).toHaveTextContent('Đang kiểm tra');
    expect(screen.getByTestId('readiness-status')).not.toHaveTextContent('Hệ thống sẵn sàng');

    resolveSecond(jsonResponse(NOT_READY_PAYLOAD, 503));
    await waitFor(() => {
      expect(screen.getByTestId('readiness-status')).toHaveTextContent('Database chưa sẵn sàng');
    });

    // 3rd check -> recovery to 200 ready
    fireEvent.click(screen.getByRole('button', { name: /kiểm tra lại/i }));
    await waitFor(() => {
      expect(screen.getByTestId('readiness-status')).toHaveTextContent('Hệ thống sẵn sàng');
    });
  });

  it('displays service unreachable on network error', async () => {
    const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError('Network failure'));

    render(<ReadinessPanel fetchFn={fetchMock} />);
    fireEvent.click(screen.getByRole('button', { name: /kiểm tra/i }));

    await waitFor(() => {
      expect(screen.getByTestId('readiness-status')).toHaveTextContent(
        'Dịch vụ không truy cập được',
      );
    });
  });
});
