import { expect, test } from '@playwright/test';

test.describe('Foundation Readiness E2E', () => {
  test('real stack: checks /api/health/ready via Vite proxy and shows ready state', async ({
    page,
  }) => {
    await page.goto('/login');
    await expect(page.getByTestId('readiness-status')).toHaveText('Chưa kiểm tra');

    const responsePromise = page.waitForResponse(
      (res) => res.url().includes('/api/health/ready') && res.request().method() === 'GET',
    );

    await page.getByRole('button', { name: 'Kiểm tra kết nối' }).click();
    const response = await responsePromise;

    expect(response.status()).toBe(200);
    expect(response.headers()['cache-control']).toBe('no-store');
    expect(await response.json()).toEqual({ status: 'ready' });

    await expect(page.getByTestId('readiness-status')).toHaveText('Hệ thống sẵn sàng');
  });

  test('simulated proxy error: shows service unreachable without stale ready state', async ({
    page,
  }) => {
    await page.route('**/api/health/ready', async (route) => {
      await route.fulfill({
        status: 502,
        contentType: 'text/plain',
        body: 'Bad Gateway',
      });
    });

    await page.goto('/login');
    await page.getByRole('button', { name: 'Kiểm tra kết nối' }).click();

    await expect(page.getByTestId('readiness-status')).toHaveText('Dịch vụ không truy cập được');
  });

  test('real backend stopped: shows service unreachable via Vite proxy', async ({ page }) => {
    test.skip(
      process.env.E2E_EXPECT_BACKEND_DOWN !== '1',
      'Set E2E_EXPECT_BACKEND_DOWN=1 when running with backend stopped (T012)',
    );

    await page.goto('/login');
    await page.getByRole('button', { name: 'Kiểm tra kết nối' }).click();

    await expect(page.getByTestId('readiness-status')).toHaveText('Dịch vụ không truy cập được');
  });
});
