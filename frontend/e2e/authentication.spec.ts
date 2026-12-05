import { expect, test, type Page } from '@playwright/test';

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? '';
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? '';

function requireE2ECredentials() {
  test.skip(
    !ADMIN_EMAIL || !ADMIN_PASSWORD,
    'Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD for real-stack E2E',
  );
}

async function uiLogin(page: Page, email: string, password: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Đăng nhập' }).click();
}

test.describe('Feature 002 Authentication E2E (Real Stack)', () => {
  test.beforeEach(() => {
    requireE2ECredentials();
  });

  test('restores session on reload without storing tokens in web storage and enforces logout', async ({
    page,
  }) => {
    await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/$/);

    await page.getByTestId('current-user-badge').click();
    await page.getByRole('menuitem', { name: 'Hồ sơ cá nhân' }).click();
    await expect(page).toHaveURL(/\/me$/);
    await expect(page.getByTestId('profile-email')).toHaveText(ADMIN_EMAIL);

    // Reload preserves authenticated session via refresh cookie
    await page.reload();
    await expect(page.getByTestId('profile-email')).toHaveText(ADMIN_EMAIL);

    // Access token must never be stored in localStorage or sessionStorage
    const storageDump = await page.evaluate(() => ({
      local: JSON.stringify(window.localStorage),
      session: JSON.stringify(window.sessionStorage),
    }));
    expect(storageDump.local).not.toContain('access_token');
    expect(storageDump.session).not.toContain('access_token');

    // Wait for server revocation before navigating away from the logout request.
    const logoutResponse = page.waitForResponse(
      (response) =>
        response.url().endsWith('/api/auth/logout') && response.request().method() === 'POST',
    );
    await page.getByTestId('current-user-badge').click();
    await page.getByRole('menuitem', { name: 'Đăng xuất' }).click();
    expect((await logoutResponse).status()).toBe(204);
    await expect(page).toHaveURL(/\/login$/);

    // Protected route after logout redirects to /login
    await page.goto('/me');
    await expect(page).toHaveURL(/\/login$/);
  });

  test('coordinates logout across multiple tabs in the same browser context while keeping independent device contexts isolated', async ({
    browser,
  }) => {
    const contextA = await browser.newContext();
    const contextB = await browser.newContext();

    try {
      const tab1 = await contextA.newPage();
      const tab2 = await contextA.newPage();
      const deviceB = await contextB.newPage();

      await uiLogin(tab1, ADMIN_EMAIL, ADMIN_PASSWORD);
      await expect(tab1).toHaveURL(/\/$/);

      await tab2.goto('/me');
      await expect(tab2.getByTestId('profile-email')).toHaveText(ADMIN_EMAIL);

      await uiLogin(deviceB, ADMIN_EMAIL, ADMIN_PASSWORD);
      await expect(deviceB).toHaveURL(/\/$/);

      // Logout in tab1 invalidates tab2 via BroadcastChannel, leaving deviceB active
      await tab1.getByTestId('current-user-badge').click();
      await tab1.getByRole('menuitem', { name: 'Đăng xuất' }).click();
      await expect(tab1).toHaveURL(/\/login$/);
      await expect(tab2).toHaveURL(/\/login$/);

      await deviceB.reload();
      await expect(deviceB.getByTestId('current-user-badge')).toContainText('ADMIN');
    } finally {
      await contextA.close();
      await contextB.close();
    }
  });

  test('enforces C1 (422/409 X-Expected-Session), S3 (413 body limit), and 429 login rate limit on real Backend', async ({
    page,
  }) => {
    await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/$/);

    // C1: invalid UUID -> 422 VALIDATION_ERROR without clearing session
    const invalidRefresh = await page.request.post('/api/auth/refresh', {
      headers: {
        Origin: 'http://127.0.0.1:5173',
        'X-CSRF-Protection': '1',
        'X-Expected-Session': 'not-a-uuid',
      },
    });
    expect(invalidRefresh.status()).toBe(422);
    expect((await invalidRefresh.json()).code).toBe('VALIDATION_ERROR');

    // C1: mismatched valid UUID -> 409 SESSION_CONTEXT_CHANGED without rotating or revoking
    const mismatchRefresh = await page.request.post('/api/auth/refresh', {
      headers: {
        Origin: 'http://127.0.0.1:5173',
        'X-CSRF-Protection': '1',
        'X-Expected-Session': '00000000-0000-4000-8000-000000000000',
      },
    });
    expect(mismatchRefresh.status()).toBe(409);
    expect((await mismatchRefresh.json()).code).toBe('SESSION_CONTEXT_CHANGED');

    // C1 on logout: invalid UUID -> 422 VALIDATION_ERROR
    const invalidLogout = await page.request.post('/api/auth/logout', {
      headers: {
        Origin: 'http://127.0.0.1:5173',
        'X-CSRF-Protection': '1',
        'X-Expected-Session': 'bad-uuid',
      },
    });
    expect(invalidLogout.status()).toBe(422);

    // Session must still be intact after 422/409
    await page.reload();
    await expect(page.getByTestId('current-user-badge')).toContainText('ADMIN');

    // S3: login body > 16,384 bytes -> 413 LOGIN_BODY_TOO_LARGE
    const largePassword = 'A'.repeat(16_500);
    const largeLogin = await page.request.post('/api/auth/login', {
      headers: {
        Origin: 'http://127.0.0.1:5173',
        'X-CSRF-Protection': '1',
        'Content-Type': 'application/json',
      },
      data: JSON.stringify({ email: 'oversize.e2e@example.com', password: largePassword }),
    });
    expect(largeLogin.status()).toBe(413);
    expect((await largeLogin.json()).code).toBe('LOGIN_BODY_TOO_LARGE');

    // 429 rate limit after 5 failed attempts for a synthetic email
    const rateEmail = `ratelimit.${Date.now()}@example.com`;
    for (let i = 0; i < 5; i += 1) {
      const failResp = await page.request.post('/api/auth/login', {
        headers: {
          Origin: 'http://127.0.0.1:5173',
          'X-CSRF-Protection': '1',
        },
        data: { email: rateEmail, password: 'Wrong-Password-123!' },
      });
      expect(failResp.status()).toBe(401);
    }

    const blockedResp = await page.request.post('/api/auth/login', {
      headers: {
        Origin: 'http://127.0.0.1:5173',
        'X-CSRF-Protection': '1',
      },
      data: { email: rateEmail, password: 'Wrong-Password-123!' },
    });
    expect(blockedResp.status()).toBe(429);
    expect((await blockedResp.json()).code).toBe('LOGIN_RATE_LIMITED');
    expect(Number(blockedResp.headers()['retry-after'])).toBeGreaterThan(0);
  });

  async function provisionOnboardedUser(
    page: Page,
    role: 'DOCTOR' | 'STAFF',
    email: string,
    finalPassword: string,
  ) {
    const tempPassword = `Temp-SC001-${role}-99!`;
    const headers = {
      Origin: 'http://127.0.0.1:5173',
      'X-CSRF-Protection': '1',
    };

    const adminLogin = await page.request.post('/api/auth/login', {
      headers,
      data: { email: ADMIN_EMAIL, password: ADMIN_PASSWORD },
    });
    expect(adminLogin.status()).toBe(200);
    const adminToken = ((await adminLogin.json()) as { access_token: string }).access_token;

    const createResp = await page.request.post('/api/admin/users', {
      headers: { ...headers, Authorization: `Bearer ${adminToken}` },
      data: {
        email,
        display_name: `${role} SC-001`,
        role,
        temporary_password: tempPassword,
      },
    });
    expect(createResp.status()).toBe(201);

    const userTempLogin = await page.request.post('/api/auth/login', {
      headers,
      data: { email, password: tempPassword },
    });
    expect(userTempLogin.status()).toBe(200);
    const userTempToken = ((await userTempLogin.json()) as { access_token: string }).access_token;

    const changeResp = await page.request.post('/api/auth/change-password', {
      headers: { ...headers, Authorization: `Bearer ${userTempToken}` },
      data: { current_password: tempPassword, new_password: finalPassword },
    });
    expect(changeResp.status()).toBe(204);
    await page.context().clearCookies();
  }

  for (const role of ['DOCTOR', 'STAFF'] as const) {
    test(`SC-001: ${role} login -> profile -> reload restores session via refresh and /me -> logout`, async ({
      page,
    }) => {
      const userEmail = `sc001.${role.toLowerCase()}.${Date.now()}@example.com`;
      const userPassword = `Final-SC001-${role}-99!`;

      await provisionOnboardedUser(page, role, userEmail, userPassword);

      await uiLogin(page, userEmail, userPassword);
      await expect(page).toHaveURL(/\/$/);
      await expect(page.getByTestId('current-user-badge')).toContainText(role);

      await page.getByTestId('current-user-badge').click();
      await page.getByRole('menuitem', { name: 'Hồ sơ cá nhân' }).click();
      await expect(page).toHaveURL(/\/me$/);
      await expect(page.getByTestId('profile-email')).toHaveText(userEmail);
      await expect(page.getByTestId('profile-role')).toHaveText(role);

      const refreshPromise = page.waitForResponse(
        (res) => res.url().includes('/api/auth/refresh') && res.request().method() === 'POST',
      );
      const mePromise = page.waitForResponse(
        (res) => res.url().includes('/api/auth/me') && res.request().method() === 'GET',
      );

      await page.reload();

      const refreshRes = await refreshPromise;
      expect(refreshRes.status()).toBe(200);
      expect(refreshRes.headers()['cache-control']).toBe('no-store');

      const meRes = await mePromise;
      expect(meRes.status()).toBe(200);
      expect(meRes.request().headers()['x-user-activity']).toBeUndefined();

      await expect(page.getByTestId('profile-email')).toHaveText(userEmail);
      await expect(page.getByTestId('profile-role')).toHaveText(role);

      const logoutPromise = page.waitForResponse(
        (res) => res.url().includes('/api/auth/logout') && res.request().method() === 'POST',
      );
      await page.getByTestId('current-user-badge').click();
      await page.getByRole('menuitem', { name: 'Đăng xuất' }).click();
      const logoutRes = await logoutPromise;
      expect(logoutRes.status()).toBe(204);
      await expect(page).toHaveURL(/\/login$/);
    });
  }
});
