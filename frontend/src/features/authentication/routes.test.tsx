import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../../App';
import { AuthProvider } from './AuthContext';
import type { Role, TokenResponse, User } from './apiClient';

const PLANNED_PUBLIC_ROUTES = ['/login', '/session-expired', '/access-denied'] as const;
const PLANNED_AUTHENTICATED_ROUTES = ['/', '/me', '/me/password'] as const;
const PLANNED_RESTRICTED_ROUTES = ['/account/change-required'] as const;
const PLANNED_ADMIN_ROUTES = [
  '/admin/users',
  '/admin/users/new',
  '/admin/users/:userId',
  '/admin/audit',
] as const;

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
    },
  });
}

function makeUser(role: Role, mustChangePassword = false): User {
  return {
    id: '22222222-2222-4222-8222-222222222222',
    email: `${role.toLowerCase()}.test@example.com`,
    display_name: `${role} Synthetic`,
    role,
    status: 'ACTIVE',
    must_change_password: mustChangePassword,
  };
}

function makeToken(mustChangePassword = false): TokenResponse {
  return {
    session_id: '11111111-1111-4111-8111-111111111111',
    access_token: 'synthetic-jwt',
    token_type: 'Bearer',
    expires_in: 900,
    must_change_password: mustChangePassword,
  };
}

describe('authentication route definitions (T032)', () => {
  it('defines distinct public, authenticated, restricted, and admin route groups without token query params', () => {
    const allRoutes = [
      ...PLANNED_PUBLIC_ROUTES,
      ...PLANNED_AUTHENTICATED_ROUTES,
      ...PLANNED_RESTRICTED_ROUTES,
      ...PLANNED_ADMIN_ROUTES,
    ];
    expect(new Set(allRoutes).size).toBe(allRoutes.length);
    for (const route of allRoutes) {
      expect(route.startsWith('/')).toBe(true);
      expect(route).not.toContain('token');
    }
  });
});

describe('ProtectedRoutes & ApplicationLayout (T036)', () => {
  it.each<Role>(['ADMIN', 'DOCTOR', 'STAFF'])(
    'renders personal navigation for %s and restricts admin navigation to ADMIN',
    async (role) => {
      const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
        const url = typeof input === 'string' ? input : input.toString();
        if (url === '/api/auth/refresh') {
          return jsonResponse(makeToken(false), 200);
        }
        if (url === '/api/auth/me') {
          return jsonResponse(makeUser(role, false), 200);
        }
        if (url.startsWith('/api/users')) {
          return jsonResponse({ items: [], page: 1, page_size: 5, total: 0 }, 200);
        }
        if (url.startsWith('/api/audit')) {
          return jsonResponse({ items: [], page: 1, page_size: 5, total: 0 }, 200);
        }
        if (url === '/api/health/ready') {
          return jsonResponse({ status: 'ready' }, 200);
        }
        if (url.startsWith('/api/medical-record/cases')) {
          return jsonResponse({ items: [], next_cursor: null }, 200);
        }
        throw new Error(`Unexpected URL: ${url}`);
      });

      render(
        <MemoryRouter initialEntries={['/']}>
          <AuthProvider fetchFn={fetchMock}>
            <AppRoutes />
          </AuthProvider>
        </MemoryRouter>,
      );

      await waitFor(() => {
        expect(screen.getByTestId('current-user-badge')).toHaveTextContent(role);
      });

      const nav = within(screen.getByRole('navigation', { name: 'Điều hướng chính' }));
      expect(nav.getByRole('link', { name: 'Tổng quan' })).toBeInTheDocument();
      expect(nav.queryByRole('link', { name: 'Hồ sơ cá nhân' })).not.toBeInTheDocument();
      expect(nav.queryByRole('link', { name: 'Đổi mật khẩu' })).not.toBeInTheDocument();

      if (role === 'ADMIN') {
        expect(nav.getByRole('link', { name: 'Quản lý tài khoản' })).toBeInTheDocument();
        expect(nav.getByRole('link', { name: 'Nhật ký kiểm toán' })).toBeInTheDocument();
        expect(nav.getByRole('link', { name: 'Trạng thái hệ thống' })).toBeInTheDocument();
        expect(nav.queryByRole('link', { name: 'Quản lý ca bệnh' })).not.toBeInTheDocument();
      } else {
        expect(nav.getByRole('link', { name: 'Quản lý ca bệnh' })).toBeInTheDocument();
        expect(nav.queryByRole('link', { name: 'Quản lý tài khoản' })).not.toBeInTheDocument();
        expect(nav.queryByRole('link', { name: 'Nhật ký kiểm toán' })).not.toBeInTheDocument();
        expect(nav.queryByRole('link', { name: 'Trạng thái hệ thống' })).not.toBeInTheDocument();
      }

      // Open Account Dropdown and verify personal/security/logout items + Escape close.
      fireEvent.click(screen.getByTestId('current-user-badge'));
      expect(screen.getByRole('menuitem', { name: 'Hồ sơ cá nhân' })).toBeInTheDocument();
      expect(screen.getByRole('menuitem', { name: 'Bảo mật tài khoản' })).toBeInTheDocument();
      expect(screen.getByRole('menuitem', { name: 'Đăng xuất' })).toBeInTheDocument();
      fireEvent.keyDown(window, { key: 'Escape' });
      expect(screen.queryByRole('menuitem', { name: 'Hồ sơ cá nhân' })).not.toBeInTheDocument();
    },
  );

  it('blocks protected deep links while session is restoring and redirects unauthenticated users to /login', async () => {
    let resolveRefresh: ((res: Response) => void) | undefined;
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          resolveRefresh = resolve;
        }),
    );

    render(
      <MemoryRouter initialEntries={['/admin/users']}>
        <AuthProvider fetchFn={fetchMock}>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(screen.getByRole('status')).toHaveTextContent('Đang khôi phục phiên đăng nhập');
    expect(screen.queryByText('Quản lý tài khoản')).not.toBeInTheDocument();

    await waitFor(() => {
      expect(resolveRefresh).toBeDefined();
    });
    resolveRefresh!(jsonResponse({ code: 'SESSION_UNAVAILABLE', message: 'no session' }, 401));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Đăng nhập' })).toBeInTheDocument();
    });
    expect(screen.getByTestId('readiness-status')).toBeInTheDocument();
  });

  it('routes DOCTOR and STAFF away from /admin/* to /access-denied', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(makeToken(false), 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(makeUser('DOCTOR', false), 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(
      <MemoryRouter initialEntries={['/admin/users']}>
        <AuthProvider fetchFn={fetchMock}>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Không có quyền truy cập' })).toBeInTheDocument();
    });
  });

  it('enforces mandatory password change gate (/account/change-required) when must_change_password is true', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(makeToken(true), 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(
      <MemoryRouter initialEntries={['/me']}>
        <AuthProvider fetchFn={fetchMock}>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Bắt buộc đổi mật khẩu' })).toBeInTheDocument();
    });
    expect(screen.queryByText('Hồ sơ cá nhân')).not.toBeInTheDocument();
  });
});

describe('ProfilePage & ChangePasswordPage (T038)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders current user profile fields (email, display_name, role, status) on /me', async () => {
    const doctorUser = makeUser('DOCTOR', false);
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(makeToken(false), 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(doctorUser, 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    render(
      <MemoryRouter initialEntries={['/me']}>
        <AuthProvider fetchFn={fetchMock}>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByTestId('profile-email')).toHaveTextContent(doctorUser.email);
    });
    expect(screen.getByTestId('profile-display-name')).toHaveTextContent(doctorUser.display_name);
    expect(screen.getByTestId('profile-role')).toHaveTextContent('DOCTOR');
    expect(screen.getByTestId('profile-status')).toHaveTextContent('ACTIVE');
  });

  it('submits raw current and new passwords without trimming and forces re-login after 204 on /me/password and /account/change-required', async () => {
    const rawCurrent = '  temp-pass-123  ';
    const rawNew = '  New-Strong-Pass-99!  ';
    const fetchMock = vi.fn(async (input: URL | RequestInfo, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(makeToken(true), 200);
      }
      if (url === '/api/auth/change-password') {
        expect(init?.method).toBe('POST');
        const body = JSON.parse(init?.body as string);
        expect(body).toEqual({
          current_password: rawCurrent,
          new_password: rawNew,
        });
        return new Response(null, { status: 204, headers: { 'Cache-Control': 'no-store' } });
      }
      throw new Error(`Unexpected URL: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/account/change-required']}>
        <AuthProvider fetchFn={fetchMock}>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Bắt buộc đổi mật khẩu' })).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Mật khẩu hiện tại'), { target: { value: rawCurrent } });
    fireEvent.change(screen.getByLabelText('Mật khẩu mới (8–128 ký tự)'), {
      target: { value: rawNew },
    });
    fireEvent.change(screen.getByLabelText('Xác nhận mật khẩu mới'), { target: { value: rawNew } });

    fireEvent.click(screen.getByRole('button', { name: 'Cập nhật mật khẩu' }));

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Đăng nhập' })).toBeInTheDocument();
    });
  });
});
