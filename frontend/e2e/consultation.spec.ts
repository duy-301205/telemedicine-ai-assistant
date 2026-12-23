import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '../..');
const PRIMARY_PDF = path.join(
  REPO_ROOT,
  'backend/app/modules/extraction/fixtures/synthetic_case_primary.pdf',
);
const PRIMARY_CXR = path.join(
  REPO_ROOT,
  'backend/app/modules/xray/fixtures/synthetic_cxr_primary.png',
);

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? '';
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? '';
const TEMP_PASSWORD = process.env.E2E_SYNTHETIC_TEMP_PASSWORD ?? 'Temp-Consult-Pass-99!';
const USER_PASSWORD = process.env.E2E_SYNTHETIC_NEW_PASSWORD ?? 'Final-Consult-Pass-99!';
const HOST_EMAIL = process.env.E2E_CONSULTATION_HOST_EMAIL ?? '';
const HOST_PASSWORD = process.env.E2E_CONSULTATION_HOST_PASSWORD ?? '';
const MEETING_KEY = process.env.E2E_CONSULTATION_MEETING_KEY ?? '';
const SCREENSHOT_DIR = process.env.E2E_CONSULTATION_SCREENSHOT_DIR ?? '';

function requireAdminCredentials() {
  test.skip(
    !ADMIN_EMAIL || !ADMIN_PASSWORD,
    'Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD for real-stack consultation E2E',
  );
}

async function saveScreenshot(page: Page, filename: string) {
  if (!SCREENSHOT_DIR) {
    return;
  }
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, filename), fullPage: true });
}

async function uiLogin(page: Page, email: string, password: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByRole('textbox', { name: 'Mật khẩu' }).fill(password);
  const [loginResp] = await Promise.all([
    page.waitForResponse(
      (res) => res.url().endsWith('/api/auth/login') && res.request().method() === 'POST',
    ),
    page.getByRole('button', { name: 'Đăng nhập' }).click(),
  ]);
  expect(loginResp.status()).toBe(200);
  await expect(page).not.toHaveURL(/\/login$/, { timeout: 20_000 });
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

async function createAndOnboardUser(
  page: Page,
  email: string,
  displayName: string,
  role: 'DOCTOR' | 'STAFF',
) {
  await page.goto('/admin/users/new');
  await page.getByRole('textbox', { name: 'Email', exact: true }).fill(email);
  await page.getByLabel('Tên hiển thị').fill(displayName);
  await page.getByLabel('Vai trò').selectOption(role);
  await page.getByLabel('Mật khẩu tạm thời (8–128 ký tự)', { exact: true }).fill(TEMP_PASSWORD);
  await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
  await expect(page).toHaveURL(/\/admin\/users\/[0-9a-f-]+$/);
}

async function completeFirstLoginPasswordChange(page: Page, email: string) {
  await uiLogin(page, email, TEMP_PASSWORD);
  await expect(page).toHaveURL(/\/account\/change-required$/);
  await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill(TEMP_PASSWORD);
  await page.getByLabel('Mật khẩu mới (8–128 ký tự)', { exact: true }).fill(USER_PASSWORD);
  await page.getByLabel('Xác nhận mật khẩu mới', { exact: true }).fill(USER_PASSWORD);
  await page.getByRole('button', { name: 'Cập nhật mật khẩu' }).click();
  await expect(page).toHaveURL(/\/login$/);
}

test('real-stack doctor report editor, confirmation, export, consultation lifecycle, mock Zoom OAuth, RBAC, and responsive layout', async ({
  page,
}) => {
  requireAdminCredentials();
  if (process.env.CI) {
    expect(MEETING_KEY, 'CI must exercise the mock Zoom lifecycle').not.toBe('');
  }
  test.setTimeout(240_000);

  // Serve a mock module only to this browser context. OAuth and join config
  // continue through the real backend.
  await page.route(/\/node_modules\/\.vite\/deps\/@zoom_meetingsdk_embedded\.js(?:\?|$)/, (route) =>
    route.fulfill({
      contentType: 'text/javascript',
      body: `export default {
        createClient() {
          return {
            async init({zoomAppRoot}) {
              const stage = document.createElement('div');
              stage.dataset.testid = 'mock-zoom-initialized';
              stage.style.width = '100%';
              stage.style.minHeight = '180px';
              zoomAppRoot.append(stage);
            },
            async join() {},
            async leaveMeeting() {}
          };
        },
        destroyClient() { document.querySelector('[data-testid="mock-zoom-initialized"]')?.remove(); }
      };`,
    }),
  );
  await page.route(/^https:\/\/[^/]*\.zoom\.us\//, (route) => route.abort());
  await page.route('https://zoom.us/**', (route) => route.abort());

  async function assertNoOverflow(width: number, phase: string) {
    const dimensions = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
      viewportWidth: window.innerWidth,
    }));
    console.log(
      `Consultation layout ${phase} ${width}px: ${dimensions.scrollWidth}/${dimensions.clientWidth}`,
    );
    expect(dimensions.viewportWidth).toBe(width);
    expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.clientWidth);
  }

  // Intercept Zoom OAuth authorize URL strictly in test infrastructure to avoid external network requests.
  await page.route(/^https:\/\/zoom\.us\/oauth\/authorize\?/, async (route) => {
    const url = new URL(route.request().url());
    expect(url.searchParams.get('client_id')).toBe('mock-zoom-oauth-client');
    const state = url.searchParams.get('state') ?? '';
    const redirectUri = url.searchParams.get('redirect_uri') ?? '';
    const callbackUrl = new URL(redirectUri);
    callbackUrl.searchParams.set('state', state);
    callbackUrl.searchParams.set('code', 'synthetic-e2e-oauth-code');
    await route.fulfill({
      status: 302,
      headers: { Location: callbackUrl.toString() },
      body: '',
    });
  });

  const suffix = `${Date.now()}-${Math.floor(Math.random() * 1000)}`;
  const fallbackDoctorEmail = `doc.consult.${suffix}@example.com`;
  const memberDoctorEmail = `mem.consult.${suffix}@example.com`;
  const outsiderEmail = `out.consult.${suffix}@example.com`;
  const staffEmail = `staff.consult.${suffix}@example.com`;

  const hostLoginEmail = HOST_EMAIL || fallbackDoctorEmail;
  const hostLoginPassword = HOST_EMAIL ? HOST_PASSWORD : USER_PASSWORD;

  await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await expect(page).toHaveURL(/\/$/);
  if (!HOST_EMAIL) {
    await createAndOnboardUser(page, fallbackDoctorEmail, 'BS. Hội chẩn', 'DOCTOR');
  }
  await createAndOnboardUser(page, memberDoctorEmail, 'BS. Thành viên', 'DOCTOR');
  await createAndOnboardUser(page, outsiderEmail, 'BS. Ngoài ca', 'DOCTOR');
  await createAndOnboardUser(page, staffEmail, `NV. Hội chẩn ${suffix}`, 'STAFF');
  await uiLogout(page);

  if (!HOST_EMAIL) {
    await completeFirstLoginPasswordChange(page, fallbackDoctorEmail);
  }
  await completeFirstLoginPasswordChange(page, memberDoctorEmail);
  await completeFirstLoginPasswordChange(page, outsiderEmail);
  await completeFirstLoginPasswordChange(page, staffEmail);

  // 1. Host DOCTOR logs in, creates case, prepares sources + AI report
  await uiLogin(page, hostLoginEmail, hostLoginPassword);
  await expect(page).toHaveURL(/\/$/);
  await page.goto('/medical-record/cases');
  await page.getByRole('button', { name: 'Tạo ca bệnh' }).click();
  const doctorCreateDialog = page.getByRole('dialog', { name: 'Tạo ca bệnh mới' });
  await doctorCreateDialog.getByRole('button', { name: 'Tạo ca bệnh' }).click();
  await expect(page).toHaveURL(/\/medical-record\/cases\/[0-9a-f-]+$/);
  const caseUrl = page.url();
  const caseId = caseUrl.split('/').pop()!;

  // Upload PDF & wait for Mock AI extraction
  await page.locator('#medical-pdf-input').setInputFiles(PRIMARY_PDF);
  await page.getByRole('button', { name: 'Tải lên PDF' }).click();
  await expect(page.getByText('Đã có hồ sơ PDF')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('heading', { level: 3, name: 'Triệu chứng' })).toBeVisible({
    timeout: 20_000,
  });

  // Upload X-ray & run Mock AI analysis
  await page.getByRole('tab', { name: 'Ảnh X-quang' }).click();
  await page.getByTestId('xray-empty-upload-btn').click();
  await page.getByTestId('xray-file-input').setInputFiles(PRIMARY_CXR);
  await page.getByTestId('xray-pa-confirm').check();
  await page.getByTestId('xray-upload-submit').click();
  await expect(page.getByRole('button', { name: 'Chạy phân tích Mock AI' })).toBeVisible({
    timeout: 20_000,
  });
  await page.getByRole('button', { name: 'Chạy phân tích Mock AI' }).click();
  await expect(page.getByText('Cardiomegaly').first()).toBeVisible({ timeout: 20_000 });

  // Generate AI preliminary report
  await page.getByRole('tab', { name: 'Báo cáo hội chẩn' }).click();
  await page.getByTestId('report-generate-btn').click();
  await expect(page.getByTestId('report-document-card')).toBeVisible({ timeout: 20_000 });

  // 2. US1: Doctor Report Editor -> edit -> save draft -> confirm -> export PDF & JSON
  await page.getByTestId('report-edit-btn').click();
  await expect(page.getByText(/Duyệt & chỉnh sửa báo cáo của bác sĩ/i)).toBeVisible({
    timeout: 20_000,
  });

  await page.getByRole('button', { name: 'Sửa' }).first().click();
  const doctorEditBox = page.locator('textarea[id^="doctor-edit-"]').first();
  await doctorEditBox.fill('Nhận định bác sĩ xác nhận E2E: theo dõi sát triệu chứng hô hấp.');
  await page.getByLabel('Ghi chú bổ sung của bác sĩ').fill('Ghi chú đối chiếu lâm sàng E2E.');

  await page.getByRole('button', { name: 'Lưu nháp' }).click();
  await expect(page.getByText(/Đã lưu nháp bác sĩ \(revision 1\)/i)).toBeVisible({
    timeout: 20_000,
  });

  await page.getByRole('button', { name: /Xác nhận báo cáo/i }).click();
  await expect(page.getByTestId('confirmed-report-card')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText('Đã xác nhận ✓')).toBeVisible();
  await expect(page.getByText('Bác sĩ chỉnh sửa')).toBeVisible();
  await saveScreenshot(page, 'consultation-doctor-report.png');

  const [jsonExportResp] = await Promise.all([
    page.waitForResponse(
      (res) => res.url().includes('/export/json') && res.request().method() === 'GET',
    ),
    page.getByRole('button', { name: 'Xuất JSON' }).click(),
  ]);
  expect(jsonExportResp.status()).toBe(200);

  const [pdfExportResp] = await Promise.all([
    page.waitForResponse(
      (res) => res.url().includes('/export/pdf') && res.request().method() === 'GET',
    ),
    page.getByRole('button', { name: 'Xuất PDF' }).click(),
  ]);
  expect(pdfExportResp.status()).toBe(200);

  // 3. US2 & US3: Consultation creation, lifecycle, mock OAuth & responsive layout
  await page.getByRole('tab', { name: 'Hội chẩn trực tuyến' }).click();
  await page.getByRole('button', { name: 'Tạo phiên hội chẩn từ bản xác nhận hiện hành' }).click();
  await expect(page.getByText('Chuẩn bị (PREPARING)')).toBeVisible({ timeout: 20_000 });

  if (MEETING_KEY) {
    await page.getByLabel(/Mã bí danh phòng Zoom/i).fill(MEETING_KEY);
    await page.getByRole('button', { name: 'Lưu chuẩn bị phiên' }).click();
    await expect(page.getByText(/Đã cập nhật chuẩn bị phiên hội chẩn/i)).toBeVisible({
      timeout: 20_000,
    });

    await page.getByRole('button', { name: 'Bắt đầu hội chẩn' }).click();
    await expect(page.getByText('Đang hội chẩn (IN_PROGRESS)')).toBeVisible({ timeout: 20_000 });

    // Host requests embedded join -> 409 ZOOM_HOST_AUTH_REQUIRED -> triggers mock OAuth redirect & real callback
    await page.getByRole('button', { name: 'Mở phòng họp Zoom trong trang' }).click();
    await expect(
      page.getByRole('button', { name: 'Ủy quyền tài khoản Zoom chủ trì (OAuth)' }),
    ).toBeVisible({ timeout: 20_000 });

    await page.getByRole('button', { name: 'Ủy quyền tài khoản Zoom chủ trì (OAuth)' }).click();
    await expect(page).toHaveURL(
      new RegExp(`/medical-record/cases/${caseId}\\?tab=consultation$`),
      {
        timeout: 20_000,
      },
    );
    await expect(page.getByRole('tab', { name: 'Hội chẩn trực tuyến' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await page.setViewportSize({ width: 1280, height: 800 });
    await assertNoOverflow(1280, 'before SDK');
    await page.getByRole('button', { name: 'Mở phòng họp Zoom trong trang' }).click();
    await expect(page.getByTestId('mock-zoom-initialized')).toBeVisible();
    await expect(page.getByText('SDK: Đang kết nối')).toBeVisible();
    await page.getByRole('button', { name: 'Lấy Meeting Link dự phòng' }).click();
    await expect(page.getByRole('link', { name: 'Mở Zoom Meeting Link' })).toBeVisible({
      timeout: 20_000,
    });

    // Desktop 1280px no horizontal overflow check + screenshot
    await page.setViewportSize({ width: 1280, height: 800 });
    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        ),
      )
      .toBeLessThanOrEqual(0);
    await saveScreenshot(page, 'consultation-workspace-desktop.png');
    await assertNoOverflow(1280, 'mock SDK initialized');

    // Mobile 390px fallback & no horizontal overflow check + screenshot
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByText(/Màn hình hẹp \/ thiết bị di động/i)).toBeVisible();
    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        ),
      )
      .toBeLessThanOrEqual(0);
    await saveScreenshot(page, 'consultation-workspace-mobile.png');
    await assertNoOverflow(390, 'mock SDK initialized');
    await page.getByRole('button', { name: 'Rời khung Zoom (giữ phiên hội chẩn)' }).click();
    await expect(page.getByTestId('mock-zoom-initialized')).toHaveCount(0);
    await assertNoOverflow(390, 'after SDK cleanup');
    await page.setViewportSize({ width: 1280, height: 800 });

    // Save outcome & complete consultation
    await page.getByLabel('Ghi chú hội chẩn').fill('Ghi chú hội chẩn E2E.');
    await page.getByLabel(/Kết quả hội chẩn/i).fill('Kết luận hội chẩn E2E: theo dõi tiếp.');
    await page.getByRole('button', { name: 'Hoàn tất hội chẩn' }).click();
    await expect(page.getByText('Đã kết thúc (COMPLETED)')).toBeVisible({ timeout: 20_000 });
  }

  // Grant access to staff via Member Drawer
  await page.getByRole('button', { name: 'Thành viên & Quyền' }).click();
  const candidateSelect = page.locator('#case-member-candidate-select');
  const staffOption = candidateSelect.locator('option', { hasText: `NV. Hội chẩn ${suffix}` });
  const staffId = await staffOption.getAttribute('value');
  expect(staffId).toBeTruthy();
  await candidateSelect.selectOption(staffId!);
  await page.getByRole('button', { name: 'Cấp quyền' }).click();
  await expect(page.getByText(staffId!)).toBeVisible({ timeout: 20_000 });
  await page.getByRole('button', { name: 'Đóng ngăn kéo' }).click();
  await uiLogout(page);

  // 4. STAFF sees summary-only in Consultation & read-only in Doctor Report
  await uiLogin(page, staffEmail, USER_PASSWORD);
  await page.goto(caseUrl);
  await page.getByRole('tab', { name: 'Báo cáo hội chẩn' }).click();
  await expect(page.getByTestId('confirmed-report-card')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText('Đã xác nhận ✓')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Xuất PDF' })).toHaveCount(0);

  await page.getByRole('tab', { name: 'Hội chẩn trực tuyến' }).click();
  await expect(page.getByText(/Chế độ xem tóm tắt dành cho STAFF/i)).toBeVisible({
    timeout: 20_000,
  });
  await uiLogout(page);

  // 5. Outsider DOCTOR cannot access case
  await uiLogin(page, outsiderEmail, USER_PASSWORD);
  await page.goto(caseUrl);
  await expect(page.getByText(/Không tìm thấy ca hoặc bạn không có quyền truy cập/i)).toBeVisible({
    timeout: 20_000,
  });
  await uiLogout(page);
});
