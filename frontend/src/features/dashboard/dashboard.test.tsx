import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { Role, TokenResponse, User } from '../authentication/apiClient';
import { SystemHealthPage } from '../readiness/SystemHealthPage';
import { DashboardPage } from './DashboardPage';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

function makeUser(role: Role): User {
  return {
    id: '99999999-9999-4999-8999-999999999999',
    email: `${role.toLowerCase()}@example.com`,
    display_name: `User ${role}`,
    role,
    status: 'ACTIVE',
    must_change_password: false,
  };
}

function createAuthFetch(
  role: Role,
  routes: (url: string, init?: RequestInit) => Response | Promise<Response>,
) {
  const token: TokenResponse = {
    session_id: 'sess-d',
    access_token: 'synthetic-jwt',
    token_type: 'Bearer',
    expires_in: 900,
    must_change_password: false,
  };
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    if (url === '/api/auth/refresh') {
      return jsonResponse(token);
    }
    if (url === '/api/auth/me') {
      return jsonResponse(makeUser(role));
    }
    return routes(url, init);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

describe('Role-based Dashboard & System Health', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders ADMIN dashboard with user/audit summary and health status without clinical data', async () => {
    const fetchFn = createAuthFetch('ADMIN', (url) => {
      if (url.startsWith('/api/admin/users')) {
        return jsonResponse({
          items: [makeUser('DOCTOR')],
          page: 1,
          page_size: 5,
          total: 3,
        });
      }
      if (url.startsWith('/api/admin/audit')) {
        return jsonResponse({
          items: [
            {
              id: 'aud-1',
              actor: null,
              target: null,
              action: 'LOGIN',
              timestamp: '2026-12-05T10:00:00Z',
              outcome: 'SUCCESS',
            },
          ],
          page: 1,
          page_size: 5,
          total: 12,
        });
      }
      if (url === '/api/health/ready') {
        return jsonResponse({ status: 'ready' });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/']}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Tổng quan hệ thống' })).toBeInTheDocument();
    expect(await screen.findByText('3')).toBeInTheDocument();
    expect(await screen.findByText('12 sự kiện')).toBeInTheDocument();
    expect(await screen.findByText('Sẵn sàng (HTTP 200)')).toBeInTheDocument();
    expect(screen.queryByText('Ca bệnh gần đây')).not.toBeInTheDocument();
  });

  it('renders DOCTOR dashboard with KPI summary, quick search, and CreateCaseDialog', async () => {
    const fetchFn = createAuthFetch('DOCTOR', (url, init) => {
      if (url === '/api/medical-record/cases/summary') {
        return jsonResponse({
          total_cases: 7,
          active_consultation_cases: 2,
          responsible_cases: 5,
          pending_confirmation_cases: 3,
          completed_consultation_cases: 1,
        });
      }
      if (url.startsWith('/api/medical-record/cases') && init?.method === 'POST') {
        return jsonResponse(
          {
            id: '11111111-1111-4111-8111-111111111111',
            created_at: '2026-12-05T10:00:00Z',
          },
          201,
        );
      }
      if (url.startsWith('/api/medical-record/cases') && url.includes('case_code=MC001')) {
        return jsonResponse({
          items: [
            {
              id: '11111111-1111-4111-8111-111111111111',
              case_code: 'MC001',
              created_at: '2026-12-05T10:00:00Z',
              has_document: true,
              has_xray: true,
              has_confirmed_report: true,
              active_consultation_state: 'IN_PROGRESS',
            },
          ],
          next_cursor: null,
        });
      }
      if (url.startsWith('/api/medical-record/cases')) {
        return jsonResponse({ items: [], next_cursor: null });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/']}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/medical-record/cases/:caseId" element={<div>Case Detail Route</div>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Không gian làm việc' })).toBeInTheDocument();
    expect(await screen.findByText('5 ca phụ trách chính')).toBeInTheDocument();
    expect(screen.getByText('7')).toBeInTheDocument();
    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
    expect(screen.getByText('1')).toBeInTheDocument();
    expect(await screen.findByText(/Chưa có ca bệnh nào/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Tìm theo mã ca'), { target: { value: 'mc001' } });
    fireEvent.click(screen.getByRole('button', { name: 'Tìm' }));
    expect(await screen.findByText('MC001')).toBeInTheDocument();
    expect(screen.getByText('Đã xác nhận báo cáo')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Tạo ca bệnh' }));
    const dialog = await screen.findByRole('dialog', { name: 'Tạo ca bệnh mới' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Tạo ca bệnh' }));

    await waitFor(() => {
      expect(screen.getByText('Case Detail Route')).toBeInTheDocument();
    });
  });

  it('renders STAFF dashboard with intake summary, case status badges, and SystemHealthPage for ADMIN', async () => {
    const fetchFn = createAuthFetch('STAFF', (url) => {
      if (url === '/api/medical-record/cases/summary') {
        return jsonResponse({
          total_cases: 9,
          active_consultation_cases: 1,
          missing_document_cases: 4,
          missing_xray_cases: 3,
        });
      }
      if (url.startsWith('/api/medical-record/cases')) {
        return jsonResponse({
          items: [
            {
              id: '22222222-2222-4222-8222-222222222222',
              case_code: 'MC002',
              created_at: '2026-12-05T10:00:00Z',
              has_document: false,
              has_xray: true,
              has_confirmed_report: false,
              active_consultation_state: null,
            },
          ],
          next_cursor: null,
        });
      }
      if (url === '/api/health/ready') {
        return jsonResponse({ status: 'ready' });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    const { rerender } = render(
      <MemoryRouter initialEntries={['/']}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <DashboardPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Tổng quan tiếp nhận' })).toBeInTheDocument();
    expect(await screen.findByText('9')).toBeInTheDocument();
    expect(screen.getByText('4')).toBeInTheDocument();
    expect(screen.getByText('3')).toBeInTheDocument();
    expect(await screen.findByText('MC002')).toBeInTheDocument();
    expect(screen.getByText('Thiếu PDF')).toBeInTheDocument();
    expect(screen.getByText('Có X-quang')).toBeInTheDocument();

    rerender(
      <MemoryRouter initialEntries={['/admin/system-health']}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <SystemHealthPage />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('heading', { name: 'Trạng thái hệ thống' })).toBeInTheDocument();
    expect(screen.getByTestId('readiness-status')).toHaveTextContent('Chưa kiểm tra');
  });
});
