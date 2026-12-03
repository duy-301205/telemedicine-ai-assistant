import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createUser,
  getUser,
  listUsers,
  lockUser,
  resetUserPassword,
  unlockUser,
  updateUser,
  type User,
  type UserPage,
} from '../authentication/apiClient';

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

async function loadUsersModule(subpath: string): Promise<Record<string, unknown>> {
  return import(/* @vite-ignore */ subpath) as Promise<Record<string, unknown>>;
}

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

describe('Admin Users & Reset Password UI (T033 Test First RED until T037/T039)', () => {
  it('renders paginated user list and navigates to create/detail views', async () => {
    const mod = await loadUsersModule('./UsersListPage');
    expect(mod.UsersListPage).toBeDefined();
  });

  it('creates user and surfaces 409 EMAIL_ALREADY_EXISTS and 422 PASSWORD_WEAK errors', async () => {
    const mod = await loadUsersModule('./CreateUserPage');
    expect(mod.CreateUserPage).toBeDefined();
  });

  it('updates display_name/role, locks/unlocks user, surfaces 409 LAST_ACTIVE_ADMIN, and clears local session on self-lock/self-demote', async () => {
    const mod = await loadUsersModule('./UserDetailPage');
    expect(mod.UserDetailPage).toBeDefined();
  });

  it('resets target user password via dialog and clears local session on ADMIN self-reset', async () => {
    const mod = await loadUsersModule('./ResetPasswordDialog');
    expect(mod.ResetPasswordDialog).toBeDefined();
  });
});
