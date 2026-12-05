import { expect, test, type Page } from '@playwright/test';

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? '';
const ADMIN_INITIAL_PASSWORD = process.env.E2E_ADMIN_INITIAL_PASSWORD ?? '';
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? '';

function requireE2ECredentials() {
  test.skip(
    !ADMIN_EMAIL || !ADMIN_INITIAL_PASSWORD || !ADMIN_PASSWORD,
    'Set E2E_ADMIN_EMAIL, E2E_ADMIN_INITIAL_PASSWORD, and E2E_ADMIN_PASSWORD for real-stack E2E',
  );
}

async function uiLogin(page: Page, email: string, password: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Đăng nhập' }).click();
}

test('onboards bootstrapped ADMIN via mandatory password change and blocks protected routes until changed', async ({
  page,
}) => {
  requireE2ECredentials();
  await uiLogin(page, ADMIN_EMAIL, ADMIN_INITIAL_PASSWORD);
  await expect(page).toHaveURL(/\/account\/change-required$/);
  await expect(page.getByRole('heading', { name: 'Bắt buộc đổi mật khẩu' })).toBeVisible();

  // Direct navigation to protected routes must redirect back to /account/change-required
  await page.goto('/me');
  await expect(page).toHaveURL(/\/account\/change-required$/);

  await page.goto('/admin/users');
  await expect(page).toHaveURL(/\/account\/change-required$/);

  // Wrong current password -> 400 CURRENT_PASSWORD_INVALID
  await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill('Wrong-Current-Pass-99!');
  await page.getByLabel('Mật khẩu mới (8–128 ký tự)', { exact: true }).fill(ADMIN_PASSWORD);
  await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(ADMIN_PASSWORD);
  await page.getByRole('button', { name: 'Cập nhật mật khẩu' }).click();
  await expect(page.getByRole('alert')).toContainText('Mật khẩu hiện tại không đúng');

  // Valid password change -> revokes sessions & redirects to /login
  await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill(ADMIN_INITIAL_PASSWORD);
  await page.getByLabel('Mật khẩu mới (8–128 ký tự)', { exact: true }).fill(ADMIN_PASSWORD);
  await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(ADMIN_PASSWORD);
  await page.getByRole('button', { name: 'Cập nhật mật khẩu' }).click();

  await expect(page).toHaveURL(/\/login$/);

  // Re-login with new password succeeds, reaches Dashboard, and navigates to System Health
  await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByTestId('current-user-badge')).toContainText('ADMIN');
  await page.getByRole('link', { name: 'Trạng thái hệ thống' }).first().click();
  await expect(page).toHaveURL(/\/admin\/system-health$/);
  await expect(page.getByTestId('readiness-status')).toBeVisible();
});
