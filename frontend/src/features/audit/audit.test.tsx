import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../../App';
import { AuthProvider } from '../authentication/AuthContext';
import {
  listAuditLogs,
  type AuditPage,
  type TokenResponse,
  type User,
} from '../authentication/apiClient';
import { AuditLogsPage } from './AuditLogsPage';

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

const ADMIN_TOKEN_RESPONSE: TokenResponse = {
  session_id: '99999999-9999-4999-8999-999999999999',
  access_token: ADMIN_TOKEN,
  token_type: 'Bearer',
  expires_in: 900,
  must_change_password: false,
};

const ADMIN_USER: User = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'admin.test@example.com',
  display_name: 'Admin Synthetic',
  role: 'ADMIN',
  status: 'ACTIVE',
  must_change_password: false,
};

const DOCTOR_USER: User = {
  ...ADMIN_USER,
  role: 'DOCTOR',
  email: 'doctor.test@example.com',
};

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

describe('AuditLogsPage UI (T040)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders read-only audit records with nullable actor/target and controlled operator_ref', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(ADMIN_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(ADMIN_USER, 200);
      }
      if (url.startsWith('/api/admin/audit-logs?')) {
        return jsonResponse(SAMPLE_AUDIT_PAGE, 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/admin/audit']}>
        <AuthProvider fetchFn={fetchMock}>
          <AuditLogsPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText('OPERATOR (posix-euid:1000)')).toBeInTheDocument();
    });
    expect(screen.getByText('Lọc trên trang hiện tại:')).toBeInTheDocument();
    expect(screen.getAllByText('BOOTSTRAP').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText('LOGIN_RATE_LIMITED').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText('Chưa xác định').length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByRole('button', { name: /xóa|sửa/i })).not.toBeInTheDocument();
  });

  it('supports pagination, empty state, and error state without write actions', async () => {
    let callCount = 0;
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(ADMIN_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(ADMIN_USER, 200);
      }
      if (url.startsWith('/api/admin/audit-logs?')) {
        callCount += 1;
        if (callCount === 1) {
          return jsonResponse({ code: 'SERVICE_UNAVAILABLE', message: 'db down' }, 503);
        }
        if (callCount === 2) {
          return jsonResponse({ ...SAMPLE_AUDIT_PAGE, total: 25 }, 200);
        }
        return jsonResponse({ items: [], page: 2, page_size: 20, total: 25 }, 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/admin/audit']}>
        <AuthProvider fetchFn={fetchMock}>
          <AuditLogsPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Không thể tải nhật ký kiểm toán');
    });

    fireEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
    await waitFor(() => {
      expect(screen.getByText('OPERATOR (posix-euid:1000)')).toBeInTheDocument();
    });
    expect(screen.getByText('Lọc trên trang hiện tại:')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Trang sau' }));
    await waitFor(() => {
      expect(screen.getByText('Không có bản ghi kiểm toán nào.')).toBeInTheDocument();
    });
  });

  it('is restricted to ADMIN role only', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(ADMIN_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(DOCTOR_USER, 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(
      <MemoryRouter initialEntries={['/admin/audit']}>
        <AuthProvider fetchFn={fetchMock}>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Không có quyền truy cập' })).toBeInTheDocument();
    });
    expect(screen.queryByText('Nhật ký kiểm toán')).not.toBeInTheDocument();
  });
});
