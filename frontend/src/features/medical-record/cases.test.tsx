import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { TokenResponse, User } from '../authentication/apiClient';
import { CaseDetailPage } from './CaseDetailPage';
import { CaseListPage } from './CaseListPage';
import {
  FIXTURE_CASE_DETAIL_EMPTY,
  FIXTURE_CASE_ID,
  FIXTURE_CASES,
  FIXTURE_DOCTORS,
  FIXTURE_MEMBER_CANDIDATES,
  FIXTURE_MEMBERS,
} from './fixtures';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

function makeUser(role: 'DOCTOR' | 'STAFF'): User {
  return {
    id: '99999999-9999-4999-8999-999999999999',
    email: `${role.toLowerCase()}@example.com`,
    display_name: role === 'DOCTOR' ? 'BS. Test' : 'NV. Test',
    role,
    status: 'ACTIVE',
    must_change_password: false,
  };
}

function createAuthFetch(
  role: 'DOCTOR' | 'STAFF',
  routes: (url: string, init?: RequestInit) => Response | Promise<Response>,
) {
  const token: TokenResponse = {
    session_id: 'sess-1',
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

describe('Medical Record Case Management (T010)', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('shows empty state, lets DOCTOR create a case, and navigates to detail', async () => {
    let created = false;
    const caseCode = 'MC001';
    const fetchFn = createAuthFetch('DOCTOR', (url, init) => {
      if (url.startsWith('/api/medical-record/cases?') || url === '/api/medical-record/cases') {
        if (init?.method === 'POST') {
          expect(JSON.parse(String(init.body))).toEqual({ responsible_doctor_id: null });
          created = true;
          return jsonResponse({ ...FIXTURE_CASES[0], case_code: caseCode }, 201);
        }
        return jsonResponse({ items: created ? [FIXTURE_CASES[0]] : [], next_cursor: null });
      }
      if (url === `/api/medical-record/cases/${FIXTURE_CASE_ID}`) {
        return jsonResponse({
          ...FIXTURE_CASE_DETAIL_EMPTY,
          case_code: caseCode,
          can_manage_access: false,
        });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/medical-record/cases']}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases" element={<CaseListPage />} />
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Chưa có ca bệnh nào/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole('searchbox', { name: 'Mã ca bệnh' }), {
      target: { value: 'mc001' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Tìm ca' }));
    await waitFor(() =>
      expect(fetchFn.mock.calls.some(([url]) => String(url).includes('case_code=MC001'))).toBe(
        true,
      ),
    );
    expect(await screen.findByText('Không tìm thấy ca bệnh với mã này.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Xóa bộ lọc' }));
    fireEvent.click(screen.getByRole('button', { name: 'Tạo ca bệnh' }));
    const dialog = await screen.findByRole('dialog', { name: 'Tạo ca bệnh mới' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Tạo ca bệnh' }));
    expect(await screen.findByRole('heading', { name: `Ca bệnh ${caseCode}` })).toBeInTheDocument();
    expect(screen.getByText('Chưa có PDF')).toBeInTheDocument();
  });

  it('lets STAFF select an active DOCTOR and handles CASE_TARGET_INELIGIBLE refresh', async () => {
    let assigneesCalls = 0;
    const fetchFn = createAuthFetch('STAFF', (url, init) => {
      if (url.startsWith('/api/medical-record/assignees')) {
        assigneesCalls += 1;
        return jsonResponse({ items: FIXTURE_DOCTORS, next_cursor: null });
      }
      if (url.startsWith('/api/medical-record/cases') && init?.method === 'POST') {
        expect(JSON.parse(String(init.body))).toEqual({
          responsible_doctor_id: FIXTURE_DOCTORS[0].id,
        });
        return jsonResponse({ code: 'CASE_TARGET_INELIGIBLE', message: 'Ineligible' }, 409);
      }
      return jsonResponse({ items: FIXTURE_CASES, next_cursor: 'cursor-2' });
    });

    render(
      <MemoryRouter initialEntries={['/medical-record/cases']}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases" element={<CaseListPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('link', { name: FIXTURE_CASE_ID })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tải thêm ca bệnh' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Tạo ca bệnh' }));
    const dialog = await screen.findByRole('dialog', { name: 'Tạo ca bệnh mới' });
    expect(
      await within(dialog).findByRole('option', { name: /BS\. Nguyễn Văn A/ }),
    ).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Tạo ca bệnh' }));

    await waitFor(() => {
      expect(screen.getByText(/không còn đủ điều kiện/i)).toBeInTheDocument();
    });
    expect(assigneesCalls).toBeGreaterThanOrEqual(2);
  });

  it('manages case members when can_manage_access is true and handles 404 access loss', async () => {
    let granted = false;
    const fetchFn = createAuthFetch('DOCTOR', (url, init) => {
      if (url === `/api/medical-record/cases/${FIXTURE_CASE_ID}`) {
        return jsonResponse(FIXTURE_CASE_DETAIL_EMPTY);
      }
      if (url === `/api/medical-record/cases/${FIXTURE_CASE_ID}/members`) {
        return jsonResponse({ items: granted ? FIXTURE_MEMBERS : [] });
      }
      if (url.startsWith(`/api/medical-record/cases/${FIXTURE_CASE_ID}/member-candidates`)) {
        return jsonResponse({
          items: granted ? [FIXTURE_MEMBER_CANDIDATES[1]] : FIXTURE_MEMBER_CANDIDATES,
          next_cursor: null,
        });
      }
      if (
        url ===
        `/api/medical-record/cases/${FIXTURE_CASE_ID}/members/${FIXTURE_MEMBER_CANDIDATES[0].id}`
      ) {
        if (init?.method === 'PUT') {
          granted = true;
          return new Response(null, { status: 204 });
        }
        if (init?.method === 'DELETE') {
          return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
        }
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByRole('tab', { name: 'Hồ sơ bệnh án' })).toBeInTheDocument();
    expect(screen.getAllByRole('tab')).toHaveLength(4);
    expect(screen.getByRole('tab', { name: 'Ảnh X-quang' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Báo cáo hội chẩn' })).toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: 'Duyệt & Xác nhận' })).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Hội chẩn trực tuyến' })).toBeInTheDocument();

    fireEvent.click(await screen.findByRole('button', { name: 'Thành viên & Quyền' }));
    expect(await screen.findByRole('dialog', { name: 'Thành viên & Quyền' })).toBeInTheDocument();
    expect(await screen.findByText(/Chưa có thành viên bổ sung/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cấp quyền' }));
    expect(await screen.findByText(FIXTURE_MEMBERS[0].user_id)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Thu hồi' }));
    expect(
      await screen.findByText('Không tìm thấy ca hoặc bạn không có quyền truy cập.'),
    ).toBeInTheDocument();
  });
});
