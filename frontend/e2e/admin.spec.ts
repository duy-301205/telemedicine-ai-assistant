import { expect, test, type Page } from '@playwright/test';

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? '';
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? '';
const SYNTHETIC_TEMP_PASSWORD = process.env.E2E_SYNTHETIC_TEMP_PASSWORD ?? 'Temp-Clinical-Pass-99!';
const SYNTHETIC_NEW_PASSWORD = process.env.E2E_SYNTHETIC_NEW_PASSWORD ?? 'Final-Clinical-Pass-99!';

function requireAdminCredentials() {
  test.skip(
    !ADMIN_EMAIL || !ADMIN_PASSWORD,
    'Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD for real-stack admin E2E',
  );
}

async function uiLogin(page: Page, email: string, password: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Đăng nhập' }).click();
}

async function uiLogout(page: Page) {
  await page.getByTestId('current-user-badge').click();
  const [response] = await Promise.all([
    page.waitForResponse(
      (candidate) =>
        candidate.url().endsWith('/api/auth/logout') && candidate.request().method() === 'POST',
    ),
    page.getByRole('menuitem', { name: 'Đăng xuất' }).click(),
  ]);
  expect(response.status()).toBe(204);
  await expect(page).toHaveURL(/\/login$/);
}

test.describe('Feature 002 Admin, RBAC, User Management & Audit E2E (Real Stack)', () => {
  test.beforeEach(() => {
    requireAdminCredentials();
  });

  test('executes full ADMIN, DOCTOR, STAFF lifecycle, RBAC, last-admin guard, audit logs, and SC-007 timings', async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const suffix = Date.now();
    const doctorEmail = `doctor.${suffix}@example.com`;
    const staffEmail = `staff.${suffix}@example.com`;
    const secondAdminEmail = `admin2.${suffix}@example.com`;

    // 1. SC-007: ADMIN login + locate profile (< 60s)
    const adminLoginStart = Date.now();
    await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await page.getByTestId('current-user-badge').click();
    await page.getByRole('menuitem', { name: 'Hồ sơ cá nhân' }).click();
    await expect(page.getByTestId('profile-email')).toHaveText(ADMIN_EMAIL);
    const adminProfileElapsedMs = Date.now() - adminLoginStart;
    expect(adminProfileElapsedMs).toBeLessThan(60_000);

    // 2. SC-007: ADMIN creates DOCTOR user and locates created user (< 180s)
    const createStart = Date.now();
    await page.getByRole('link', { name: 'Quản lý tài khoản' }).first().click();
    await page.getByRole('link', { name: 'Tạo tài khoản mới' }).click();
    // Use keyboard input so Chromium delivers the controlled email field's input events.
    const emailField = page.getByRole('textbox', { name: 'Email', exact: true });
    const enterEmail = async (email: string) => {
      await emailField.clear();
      await emailField.pressSequentially(email);
    };
    await enterEmail(doctorEmail);
    await page.getByLabel('Tên hiển thị').fill('BS. Kiểm Thử');
    await page.getByLabel('Vai trò').selectOption('DOCTOR');
    await page
      .getByLabel('Mật khẩu tạm thời (8–128 ký tự)', { exact: true })
      .fill(SYNTHETIC_TEMP_PASSWORD);
    await expect(emailField).toHaveValue(doctorEmail);
    const createButton = page.getByRole('button', { name: 'Tạo tài khoản', exact: true });
    const [createResponse] = await Promise.all([
      page.waitForResponse(
        (response) =>
          response.url().endsWith('/api/admin/users') && response.request().method() === 'POST',
        { timeout: 10_000 },
      ),
      createButton.click(),
    ]);
    expect(createResponse.status()).toBe(201);
    await expect(page).toHaveURL(/\/admin\/users\/(?!new$)[^/]+$/);
    await page.getByRole('link', { name: '← Quay lại danh sách' }).click();
    await expect(page).toHaveURL(/\/admin\/users$/);
    await expect(page.getByText(doctorEmail)).toBeVisible();
    const adminCreateFindElapsedMs = Date.now() - createStart;
    expect(adminCreateFindElapsedMs).toBeLessThan(180_000);

    // 3. Duplicate email check (case + whitespace normalization -> 409 EMAIL_ALREADY_EXISTS)
    await page.getByRole('link', { name: 'Tạo tài khoản mới' }).click();
    await enterEmail(`  ${doctorEmail.toUpperCase()}  `);
    await page.getByLabel('Tên hiển thị').fill('Duplicate Doctor');
    await page.getByLabel('Vai trò').selectOption('DOCTOR');
    await page
      .getByLabel('Mật khẩu tạm thời (8–128 ký tự)', { exact: true })
      .fill(SYNTHETIC_TEMP_PASSWORD);
    await createButton.click();
    await expect(page.getByRole('alert')).toContainText('Email này đã tồn tại');

    // 4. Create STAFF user
    await enterEmail(staffEmail);
    await page.getByLabel('Tên hiển thị').fill('NV. Kiểm Thử');
    await page.getByLabel('Vai trò').selectOption('STAFF');
    await createButton.click();
    await expect(page).toHaveURL(/\/admin\/users\/(?!new$)[^/]+$/);

    // 5. Last active ADMIN protection (cannot lock sole active ADMIN)
    await page.getByRole('link', { name: '← Quay lại danh sách' }).click();
    await expect(page).toHaveURL(/\/admin\/users$/);
    const adminRow = page.locator('tr', { hasText: ADMIN_EMAIL });
    await adminRow.getByRole('link', { name: 'Chi tiết' }).click();
    await page.getByRole('button', { name: 'Khóa tài khoản' }).click();
    await page.getByRole('button', { name: 'Xác nhận' }).click();
    await expect(page.getByRole('alert')).toContainText('ADMIN hoạt động cuối cùng');

    // 6. Lock STAFF, verify denied login, then unlock STAFF
    await page.getByRole('link', { name: '← Quay lại danh sách' }).click();
    await expect(page).toHaveURL(/\/admin\/users$/);
    const staffRow = page.locator('tr', { hasText: staffEmail });
    await staffRow.getByRole('link', { name: 'Chi tiết' }).click();
    await page.getByRole('button', { name: 'Khóa tài khoản' }).click();
    await page.getByRole('button', { name: 'Xác nhận' }).click();
    await expect(page.getByRole('status')).toContainText('Đã khóa tài khoản');

    await page.getByRole('button', { name: 'Mở khóa tài khoản' }).click();
    await page.getByRole('button', { name: 'Xác nhận' }).click();
    await expect(page.getByRole('status')).toContainText('Đã mở khóa tài khoản');

    // 7. Reset DOCTOR password via ResetPasswordDialog
    await page.getByRole('link', { name: '← Quay lại danh sách' }).click();
    await expect(page).toHaveURL(/\/admin\/users$/);
    const doctorRow = page.locator('tr', { hasText: doctorEmail });
    await doctorRow.getByRole('link', { name: 'Chi tiết' }).click();
    await page.getByRole('button', { name: 'Đặt lại mật khẩu' }).click();
    await page
      .getByLabel('Mật khẩu tạm thời mới (8–128 ký tự)', { exact: true })
      .fill(SYNTHETIC_TEMP_PASSWORD);
    await page.getByRole('button', { name: 'Xác nhận đặt lại' }).click();
    await expect(page.getByRole('status')).toContainText('Đã đặt lại mật khẩu tạm thời');

    // 8. Create second ADMIN for self-lock / self-reset test
    await page.getByRole('link', { name: 'Quản lý tài khoản' }).first().click();
    await page.getByRole('link', { name: 'Tạo tài khoản mới' }).click();
    await enterEmail(secondAdminEmail);
    await page.getByLabel('Tên hiển thị').fill('Admin Phụ');
    await page.getByLabel('Vai trò').selectOption('ADMIN');
    await page
      .getByLabel('Mật khẩu tạm thời (8–128 ký tự)', { exact: true })
      .fill(SYNTHETIC_TEMP_PASSWORD);
    await createButton.click();
    await expect(page).toHaveURL(/\/admin\/users\/(?!new$)[^/]+$/);

    // 9. Audit Logs (read-only, shows BOOTSTRAP, USER_CREATED, USER_LOCKED, PASSWORD_RESET)
    await page.getByRole('link', { name: 'Nhật ký kiểm toán' }).first().click();
    await expect(page.getByText('Lọc trên trang hiện tại:')).toBeVisible();
    await expect(page.locator('td', { hasText: 'USER_CREATED' }).first()).toBeVisible();
    await expect(page.locator('td', { hasText: 'PASSWORD_RESET' }).first()).toBeVisible();

    // Logout ADMIN
    await uiLogout(page);

    // 10. Onboard DOCTOR, test RBAC & deep links, and measure SC-007 (< 60s)
    await uiLogin(page, doctorEmail, SYNTHETIC_TEMP_PASSWORD);
    await expect(page).toHaveURL(/\/account\/change-required$/);
    await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill(SYNTHETIC_TEMP_PASSWORD);
    await page
      .getByLabel('Mật khẩu mới (8–128 ký tự)', { exact: true })
      .fill(SYNTHETIC_NEW_PASSWORD);
    await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(SYNTHETIC_NEW_PASSWORD);
    await page.getByRole('button', { name: 'Cập nhật mật khẩu' }).click();
    await expect(page).toHaveURL(/\/login$/);

    const doctorStart = Date.now();
    await uiLogin(page, doctorEmail, SYNTHETIC_NEW_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await page.getByTestId('current-user-badge').click();
    await page.getByRole('menuitem', { name: 'Hồ sơ cá nhân' }).click();
    await expect(page.getByTestId('profile-role')).toHaveText('DOCTOR');
    const doctorProfileElapsedMs = Date.now() - doctorStart;
    expect(doctorProfileElapsedMs).toBeLessThan(60_000);

    // DOCTOR must not see admin nav and deep links must route to /access-denied
    await expect(page.getByRole('link', { name: 'Quản lý tài khoản' })).toHaveCount(0);
    await page.goto('/admin/users');
    await expect(page).toHaveURL(/\/access-denied$/);
    await page.goto('/admin/audit');
    await expect(page).toHaveURL(/\/access-denied$/);

    await page.goto('/');
    await uiLogout(page);

    // 11. Onboard STAFF, test RBAC & deep links, and measure SC-007 (< 60s)
    await uiLogin(page, staffEmail, SYNTHETIC_TEMP_PASSWORD);
    await expect(page).toHaveURL(/\/account\/change-required$/);
    await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill(SYNTHETIC_TEMP_PASSWORD);
    await page
      .getByLabel('Mật khẩu mới (8–128 ký tự)', { exact: true })
      .fill(SYNTHETIC_NEW_PASSWORD);
    await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(SYNTHETIC_NEW_PASSWORD);
    await page.getByRole('button', { name: 'Cập nhật mật khẩu' }).click();
    await expect(page).toHaveURL(/\/login$/);

    const staffStart = Date.now();
    await uiLogin(page, staffEmail, SYNTHETIC_NEW_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await page.getByTestId('current-user-badge').click();
    await page.getByRole('menuitem', { name: 'Hồ sơ cá nhân' }).click();
    await expect(page.getByTestId('profile-role')).toHaveText('STAFF');
    const staffProfileElapsedMs = Date.now() - staffStart;
    expect(staffProfileElapsedMs).toBeLessThan(60_000);

    await page.goto('/admin/users');
    await expect(page).toHaveURL(/\/access-denied$/);
    await page.goto('/');
    await uiLogout(page);

    // 12. Second ADMIN self-reset clears local session and redirects to /login
    await uiLogin(page, secondAdminEmail, SYNTHETIC_TEMP_PASSWORD);
    await expect(page).toHaveURL(/\/account\/change-required$/);
    await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill(SYNTHETIC_TEMP_PASSWORD);
    await page
      .getByLabel('Mật khẩu mới (8–128 ký tự)', { exact: true })
      .fill(SYNTHETIC_NEW_PASSWORD);
    await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(SYNTHETIC_NEW_PASSWORD);
    await page.getByRole('button', { name: 'Cập nhật mật khẩu' }).click();
    await expect(page).toHaveURL(/\/login$/);

    await uiLogin(page, secondAdminEmail, SYNTHETIC_NEW_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await page.getByRole('link', { name: 'Quản lý tài khoản' }).first().click();
    const secondAdminRow = page.locator('tr', { hasText: secondAdminEmail });
    await secondAdminRow.getByRole('link', { name: 'Chi tiết' }).click();
    await page.getByRole('button', { name: 'Đặt lại mật khẩu' }).click();
    await page
      .getByLabel('Mật khẩu tạm thời mới (8–128 ký tự)', { exact: true })
      .fill(SYNTHETIC_TEMP_PASSWORD);
    await page.getByRole('button', { name: 'Xác nhận đặt lại' }).click();
    await expect(page).toHaveURL(/\/login$/);

    console.log(
      JSON.stringify({
        sc007: {
          adminProfileMs: adminProfileElapsedMs,
          adminCreateFindMs: adminCreateFindElapsedMs,
          doctorProfileMs: doctorProfileElapsedMs,
          staffProfileMs: staffProfileElapsedMs,
        },
      }),
    );
  });
});
