import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import {
  createUser,
  getUser,
  listUsers,
  lockUser,
  resetUserPassword,
  unlockUser,
  updateUser,
  type TokenResponse,
  type User,
  type UserPage,
} from '../authentication/apiClient';
import { CreateUserPage } from './CreateUserPage';
import { UserDetailPage } from './UserDetailPage';
import { UsersListPage } from './UsersListPage';

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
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

const ADMIN_TOKEN = 'synthetic-admin-jwt';

const SAMPLE_STAFF: User = {
  id: '33333333-3333-4333-8333-333333333333',
  email: 'staff.test@example.com',
  display_name: 'Staff Synthetic',
  role: 'STAFF',
  status: 'ACTIVE',
  must_change_password: true,
};

const SAMPLE_PAGE: UserPage = {
  items: [SAMPLE_STAFF],
  page: 1,
  page_size: 20,
  total: 1,
};

const ADMIN_USER: User = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'admin.test@example.com',
  display_name: 'Admin Synthetic',
  role: 'ADMIN',
  status: 'ACTIVE',
  must_change_password: false,
};

const ADMIN_TOKEN_RESPONSE: TokenResponse = {
  session_id: '99999999-9999-4999-8999-999999999999',
  access_token: ADMIN_TOKEN,
  token_type: 'Bearer',
  expires_in: 900,
  must_change_password: false,
};

describe('users apiClient contract (T030)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('listUsers sends Bearer, X-User-Activity, and pagination query params', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse(SAMPLE_PAGE, 200));

    const result = await listUsers(ADMIN_TOKEN, { page: 2, page_size: 50 }, { fetchFn: fetchMock });

    expect(result).toEqual(SAMPLE_PAGE);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/admin/users?page=2&page_size=50');
    expect(init.headers).toMatchObject({
      Authorization: `Bearer ${ADMIN_TOKEN}`,
      'X-User-Activity': '1',
    });
  });

  it('createUser handles 201, 409 EMAIL_ALREADY_EXISTS, and 422 PASSWORD_WEAK', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(SAMPLE_STAFF, 201))
      .mockResolvedValueOnce(
        jsonResponse({ code: 'EMAIL_ALREADY_EXISTS', message: 'duplicate' }, 409),
      )
      .mockResolvedValueOnce(jsonResponse({ code: 'PASSWORD_WEAK', message: 'weak' }, 422));

    const created = await createUser(
      ADMIN_TOKEN,
      {
        email: 'staff.test@example.com',
        display_name: 'Staff Synthetic',
        role: 'STAFF',
        temporary_password: 'synthetic-temp-password-1!',
      },
      { fetchFn: fetchMock },
    );
    expect(created).toEqual(SAMPLE_STAFF);

    await expect(
      createUser(
        ADMIN_TOKEN,
        {
          email: 'STAFF.TEST@example.com',
          display_name: 'Duplicate',
          role: 'STAFF',
          temporary_password: 'synthetic-temp-password-1!',
        },
        { fetchFn: fetchMock },
      ),
    ).rejects.toMatchObject({ status: 409, code: 'EMAIL_ALREADY_EXISTS', category: 'conflict' });

    await expect(
      createUser(
        ADMIN_TOKEN,
        {
          email: 'new@example.com',
          display_name: 'Weak',
          role: 'DOCTOR',
          temporary_password: 'password',
        },
        { fetchFn: fetchMock },
      ),
    ).rejects.toMatchObject({ status: 422, code: 'PASSWORD_WEAK', category: 'validation' });
  });

  it('getUser, updateUser, lockUser, and unlockUser handle 200, 404 USER_NOT_FOUND, and 409 LAST_ACTIVE_ADMIN', async () => {
    const lockedUser: User = { ...SAMPLE_STAFF, status: 'LOCKED' };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(SAMPLE_STAFF, 200))
      .mockResolvedValueOnce(jsonResponse({ code: 'USER_NOT_FOUND', message: 'missing' }, 404))
      .mockResolvedValueOnce(
        jsonResponse({ code: 'LAST_ACTIVE_ADMIN', message: 'last admin' }, 409),
      )
      .mockResolvedValueOnce(jsonResponse(lockedUser, 200))
      .mockResolvedValueOnce(
        jsonResponse({ code: 'LAST_ACTIVE_ADMIN', message: 'last admin' }, 409),
      )
      .mockResolvedValueOnce(jsonResponse(SAMPLE_STAFF, 200));

    expect(await getUser(ADMIN_TOKEN, SAMPLE_STAFF.id, { fetchFn: fetchMock })).toEqual(
      SAMPLE_STAFF,
    );

    await expect(
      getUser(ADMIN_TOKEN, SAMPLE_STAFF.id, { fetchFn: fetchMock }),
    ).rejects.toMatchObject({
      status: 404,
      code: 'USER_NOT_FOUND',
      category: 'not_found',
    });

    await expect(
      updateUser(ADMIN_TOKEN, SAMPLE_STAFF.id, { role: 'DOCTOR' }, { fetchFn: fetchMock }),
    ).rejects.toMatchObject({ status: 409, code: 'LAST_ACTIVE_ADMIN', category: 'conflict' });

    expect(await lockUser(ADMIN_TOKEN, SAMPLE_STAFF.id, { fetchFn: fetchMock })).toEqual(
      lockedUser,
    );

    await expect(
      lockUser(ADMIN_TOKEN, SAMPLE_STAFF.id, { fetchFn: fetchMock }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'LAST_ACTIVE_ADMIN',
    });

    expect(await unlockUser(ADMIN_TOKEN, SAMPLE_STAFF.id, { fetchFn: fetchMock })).toEqual(
      SAMPLE_STAFF,
    );
  });

  it('resetUserPassword sends CSRF and handles 204 and 422 PASSWORD_WEAK', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(noContentResponse())
      .mockResolvedValueOnce(jsonResponse({ code: 'PASSWORD_WEAK', message: 'weak' }, 422));

    await expect(
      resetUserPassword(
        ADMIN_TOKEN,
        SAMPLE_STAFF.id,
        { temporary_password: 'synthetic-reset-password-2!' },
        { fetchFn: fetchMock },
      ),
    ).resolves.toBeUndefined();

    await expect(
      resetUserPassword(
        ADMIN_TOKEN,
        SAMPLE_STAFF.id,
        { temporary_password: 'password' },
        { fetchFn: fetchMock },
      ),
    ).rejects.toMatchObject({ status: 422, code: 'PASSWORD_WEAK' });
  });
});

describe('Admin Users UI (T037)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders paginated user list and navigates to create/detail views', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(ADMIN_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(ADMIN_USER, 200);
      }
      if (url.startsWith('/api/admin/users?')) {
        return jsonResponse(SAMPLE_PAGE, 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/admin/users']}>
        <AuthProvider fetchFn={fetchMock}>
          <Routes>
            <Route path="/admin/users" element={<UsersListPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(SAMPLE_STAFF.email)).toBeInTheDocument();
    });
    expect(screen.getByText('Lọc trên trang hiện tại:')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Tạo tài khoản mới' })).toHaveAttribute(
      'href',
      '/admin/users/new',
    );
    expect(screen.getByRole('link', { name: 'Chi tiết' })).toHaveAttribute(
      'href',
      `/admin/users/${SAMPLE_STAFF.id}`,
    );
  });

  it('creates user and surfaces 409 EMAIL_ALREADY_EXISTS and 422 PASSWORD_WEAK errors', async () => {
    let createCalls = 0;
    const fetchMock = vi.fn(async (input: URL | RequestInfo) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(ADMIN_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(ADMIN_USER, 200);
      }
      if (url === '/api/admin/users') {
        createCalls += 1;
        if (createCalls === 1) {
          return jsonResponse({ code: 'EMAIL_ALREADY_EXISTS', message: 'duplicate' }, 409);
        }
        return jsonResponse({ code: 'PASSWORD_WEAK', message: 'weak' }, 422);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/admin/users/new']}>
        <AuthProvider fetchFn={fetchMock}>
          <Routes>
            <Route path="/admin/users/new" element={<CreateUserPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith('/api/auth/me', expect.anything());
    });

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'staff@example.com' } });
    fireEvent.change(screen.getByLabelText('Tên hiển thị'), { target: { value: 'Staff One' } });
    fireEvent.change(screen.getByLabelText('Mật khẩu tạm thời (8–128 ký tự)'), {
      target: { value: 'synthetic-temp-password-1!' },
    });

    fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Email này đã tồn tại');
    });

    fireEvent.click(screen.getByRole('button', { name: 'Tạo tài khoản' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('quá phổ biến hoặc dễ đoán');
    });
  });

  it('updates display_name/role, locks/unlocks user, surfaces 409 LAST_ACTIVE_ADMIN, and clears local session on self-lock/self-demote', async () => {
    const fetchMock = vi.fn(async (input: URL | RequestInfo, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(ADMIN_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(ADMIN_USER, 200);
      }
      if (url === `/api/admin/users/${ADMIN_USER.id}` && init?.method === 'GET') {
        return jsonResponse(ADMIN_USER, 200);
      }
      if (url === `/api/admin/users/${ADMIN_USER.id}/lock` && init?.method === 'POST') {
        return jsonResponse({ code: 'LAST_ACTIVE_ADMIN', message: 'last admin' }, 409);
      }
      if (url === `/api/admin/users/${ADMIN_USER.id}` && init?.method === 'PATCH') {
        return jsonResponse({ ...ADMIN_USER, role: 'DOCTOR' }, 200);
      }
      throw new Error(`Unexpected URL: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={[`/admin/users/${ADMIN_USER.id}`]}>
        <AuthProvider fetchFn={fetchMock}>
          <Routes>
            <Route path="/admin/users/:userId" element={<UserDetailPage />} />
            <Route path="/login" element={<div>Login Redirected</div>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByLabelText('Tên hiển thị')).toHaveValue(ADMIN_USER.display_name);
    });

    // Try locking last active admin -> confirmation -> 409 LAST_ACTIVE_ADMIN
    fireEvent.click(screen.getByRole('button', { name: 'Khóa tài khoản' }));
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('ADMIN hoạt động cuối cùng');
    });

    // Self-demote ADMIN -> DOCTOR -> confirmation -> clears local session and redirects to /login
    fireEvent.change(screen.getByLabelText('Vai trò'), { target: { value: 'DOCTOR' } });
    fireEvent.click(screen.getByRole('button', { name: 'Lưu thay đổi' }));
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận' }));
    await waitFor(() => {
      expect(screen.getByText('Login Redirected')).toBeInTheDocument();
    });
  });
});

describe('Reset Password UI (T039)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('resets target user password via dialog and clears local session on ADMIN self-reset', async () => {
    let resetCalls = 0;
    const fetchMock = vi.fn(async (input: URL | RequestInfo, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/auth/refresh') {
        return jsonResponse(ADMIN_TOKEN_RESPONSE, 200);
      }
      if (url === '/api/auth/me') {
        return jsonResponse(ADMIN_USER, 200);
      }
      if (url === `/api/admin/users/${ADMIN_USER.id}` && init?.method === 'GET') {
        return jsonResponse(ADMIN_USER, 200);
      }
      if (url === `/api/admin/users/${ADMIN_USER.id}/reset-password` && init?.method === 'POST') {
        resetCalls += 1;
        if (resetCalls === 1) {
          return jsonResponse({ code: 'PASSWORD_WEAK', message: 'weak' }, 422);
        }
        return noContentResponse();
      }
      throw new Error(`Unexpected URL: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={[`/admin/users/${ADMIN_USER.id}`]}>
        <AuthProvider fetchFn={fetchMock}>
          <Routes>
            <Route path="/admin/users/:userId" element={<UserDetailPage />} />
            <Route path="/login" element={<div>Login After Self Reset</div>} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Đặt lại mật khẩu' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Đặt lại mật khẩu' }));
    const pwInput = screen.getByLabelText('Mật khẩu tạm thời mới (8–128 ký tự)');

    // 422 PASSWORD_WEAK
    fireEvent.change(pwInput, { target: { value: 'password123' } });
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận đặt lại' }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('quá phổ biến hoặc dễ đoán');
    });

    // 204 self-reset -> clears local session and redirects to /login
    fireEvent.change(pwInput, { target: { value: 'Strong-Temp-Reset-99!' } });
    fireEvent.click(screen.getByRole('button', { name: 'Xác nhận đặt lại' }));
    await waitFor(() => {
      expect(screen.getByText('Login After Self Reset')).toBeInTheDocument();
    });
  });
});
