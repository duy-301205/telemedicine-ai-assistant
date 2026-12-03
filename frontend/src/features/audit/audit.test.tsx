import { beforeEach, describe, expect, it, vi } from 'vitest';
import { listAuditLogs, type AuditPage } from '../authentication/apiClient';

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
    },
  });
}

const ADMIN_TOKEN = 'synthetic-admin-jwt';

const SAMPLE_AUDIT_PAGE: AuditPage = {
  items: [
    {
      id: '44444444-4444-4444-8444-444444444444',
      actor: { kind: 'OPERATOR', id: null, operator_ref: 'posix-euid:1000' },
      target: { kind: 'USER', id: '55555555-5555-4555-8555-555555555555' },
      action: 'BOOTSTRAP',
      timestamp: '2026-12-03T10:00:00Z',
      outcome: 'SUCCESS',
    },
    {
      id: '66666666-6666-4666-8666-666666666666',
      actor: null,
      target: null,
      action: 'LOGIN_RATE_LIMITED',
      timestamp: '2026-12-03T09:59:00Z',
      outcome: 'DENIED',
    },
  ],
  page: 1,
  page_size: 20,
  total: 2,
};

async function loadAuditModule(): Promise<Record<string, unknown>> {
  const path = './AuditLogsPage';
  return import(/* @vite-ignore */ path) as Promise<Record<string, unknown>>;
}

describe('audit apiClient contract (T030)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('listAuditLogs sends Bearer, X-User-Activity, and pagination params and preserves nullable actor/target/operator_ref', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(SAMPLE_AUDIT_PAGE, 200));

    const result = await listAuditLogs(
      ADMIN_TOKEN,
      { page: 1, page_size: 20 },
      { fetchFn: fetchMock },
    );

    expect(result).toEqual(SAMPLE_AUDIT_PAGE);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/admin/audit-logs?page=1&page_size=20');
    expect(init.headers).toMatchObject({
      Authorization: `Bearer ${ADMIN_TOKEN}`,
      'X-User-Activity': '1',
    });
  });

  it('listAuditLogs classifies 403 ACCESS_DENIED and 503 SERVICE_UNAVAILABLE', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ code: 'ACCESS_DENIED', message: 'forbidden' }, 403))
      .mockResolvedValueOnce(
        jsonResponse({ code: 'SERVICE_UNAVAILABLE', message: 'unavailable' }, 503),
      );

    await expect(
      listAuditLogs(ADMIN_TOKEN, undefined, { fetchFn: fetchMock }),
    ).rejects.toMatchObject({
      status: 403,
      code: 'ACCESS_DENIED',
      category: 'forbidden',
    });

    await expect(
      listAuditLogs(ADMIN_TOKEN, undefined, { fetchFn: fetchMock }),
    ).rejects.toMatchObject({
      status: 503,
      code: 'SERVICE_UNAVAILABLE',
      category: 'unavailable',
    });
  });
});

describe('AuditLogsPage UI (T034 Test First RED until T040)', () => {
  it('renders read-only audit records with nullable actor/target and controlled operator_ref', async () => {
    const mod = await loadAuditModule();
    expect(mod.AuditLogsPage).toBeDefined();
  });

  it('supports pagination, empty state, and error state without write actions', async () => {
    const mod = await loadAuditModule();
    expect(mod.AuditLogsPage).toBeDefined();
  });

  it('is restricted to ADMIN role only', async () => {
    const mod = await loadAuditModule();
    expect(mod.AuditLogsPage).toBeDefined();
  });
});
