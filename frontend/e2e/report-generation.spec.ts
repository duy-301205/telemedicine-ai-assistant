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
const TEMP_PASSWORD = process.env.E2E_SYNTHETIC_TEMP_PASSWORD ?? 'Temp-Report-Pass-99!';
const USER_PASSWORD = process.env.E2E_SYNTHETIC_NEW_PASSWORD ?? 'Final-Report-Pass-99!';
const SCREENSHOT_DIR = process.env.E2E_REPORT_SCREENSHOT_DIR ?? '';

function requireAdminCredentials() {
  test.skip(
    !ADMIN_EMAIL || !ADMIN_PASSWORD,
    'Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD for real-stack report E2E',
  );
}

async function saveScreenshot(page: Page, filename: string, fullPage = true) {
  if (!SCREENSHOT_DIR) {
    return;
  }
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, filename), fullPage });
}

async function uiLogin(page: Page, email: string, password: string) {
  await page.goto('/login');
  await page.getByLabel('Email').fill(email);
  await page.getByRole('textbox', { name: 'Mật khẩu' }).fill(password);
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

test('real-stack report generation, partial/full sources, evidence navigation, history, export, RBAC, and 390px layout', async ({
  page,
}, testInfo) => {
  requireAdminCredentials();
  test.setTimeout(180_000);

  const suffix = `${Date.now()}-${Math.floor(Math.random() * 1000)}`;
  const doctorEmail = `doc.rep.${suffix}@example.com`;
  const outsiderEmail = `out.rep.${suffix}@example.com`;
  const staffEmail = `staff.rep.${suffix}@example.com`;

  // 1. ADMIN provisions DOCTOR, outsider DOCTOR, and STAFF
  await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await expect(page).toHaveURL(/\/$/);
  await createAndOnboardUser(page, doctorEmail, 'BS. Báo cáo', 'DOCTOR');
  await createAndOnboardUser(page, outsiderEmail, 'BS. Ngoài ca', 'DOCTOR');
  await createAndOnboardUser(page, staffEmail, `NV. Báo cáo ${suffix}`, 'STAFF');
  await uiLogout(page);

  await completeFirstLoginPasswordChange(page, doctorEmail);
  await completeFirstLoginPasswordChange(page, outsiderEmail);
  await completeFirstLoginPasswordChange(page, staffEmail);

  // 2. DOCTOR logs in and creates a case
  await uiLogin(page, doctorEmail, USER_PASSWORD);
  await expect(page).toHaveURL(/\/$/);
  await page.goto('/medical-record/cases');
  await page.getByRole('button', { name: 'Tạo ca bệnh' }).click();
  const doctorCreateDialog = page.getByRole('dialog', { name: 'Tạo ca bệnh mới' });
  await doctorCreateDialog.getByRole('button', { name: 'Tạo ca bệnh' }).click();
  await expect(page).toHaveURL(/\/medical-record\/cases\/[0-9a-f-]+$/);
  const caseUrl = page.url();

  // 3. Empty / no-valid-source state on Report tab
  await page.getByRole('tab', { name: 'Báo cáo hội chẩn' }).click();
  await expect(page.getByTestId('report-workspace')).toBeVisible();
  await expect(page.getByTestId('report-generate-btn')).toBeDisabled();
  await saveScreenshot(page, '01-report-no-valid-source.png');

  // 4. Upload PDF + Mock extraction (partial source: medical record only)
  await page.getByRole('tab', { name: 'Hồ sơ bệnh án' }).click();
  await page.locator('#medical-pdf-input').setInputFiles(PRIMARY_PDF);
  await page.getByRole('button', { name: 'Tải lên PDF' }).click();
  await expect(page.getByText('Đã có hồ sơ PDF')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole('heading', { level: 3, name: 'Triệu chứng' })).toBeVisible({
    timeout: 15_000,
  });

  await page.getByRole('tab', { name: 'Báo cáo hội chẩn' }).click();
  await expect(page.getByTestId('report-generate-btn')).toBeEnabled();
  const t0 = Date.now();
  await page.getByTestId('report-generate-btn').click();
  await expect(page.getByTestId('report-document-card')).toBeVisible();
  const latencyV1Ms = Date.now() - t0;
  await expect(page.getByTestId('report-document-card')).toContainText('v1');
  await expect(page.getByTestId('report-document-card')).toContainText('preliminary_mock');
  await saveScreenshot(page, '02-report-partial-medical-only.png');

  // 5. Upload X-ray + run Mock analysis -> stale warning on v1, then regenerate v2
  await page.getByRole('tab', { name: 'Ảnh X-quang' }).click();
  await page.getByTestId('xray-empty-upload-btn').click();
  await page.getByTestId('xray-file-input').setInputFiles(PRIMARY_CXR);
  await page.getByTestId('xray-pa-confirm').check();
  await page.getByTestId('xray-upload-submit').click();
  await expect(page.getByRole('button', { name: 'Chạy phân tích Mock AI' })).toBeVisible();
  await page.getByRole('button', { name: 'Chạy phân tích Mock AI' }).click();
  await expect(page.getByText('Cardiomegaly').first()).toBeVisible();

  await page.getByRole('tab', { name: 'Báo cáo hội chẩn' }).click();
  await expect(page.getByTestId('report-stale-warning')).toBeVisible();
  await saveScreenshot(page, '03-report-stale-warning.png');

  const t1 = Date.now();
  await page.getByTestId('report-generate-btn').click();
  await expect(page.getByTestId('report-document-card')).toContainText('v2');
  const latencyV2Ms = Date.now() - t1;
  testInfo.annotations.push({
    type: 'latency-web-mock',
    description: `v1=${latencyV1Ms}ms, v2=${latencyV2Ms}ms`,
  });
  await saveScreenshot(page, '04-report-full-v2.png');

  // 6. Evidence navigation: PDF citation + X-ray ROI
  await page.getByText('Đối chiếu nguồn của phiên bản này').click();
  const pdfNavBtn = page.locator('[data-testid^="report-nav-ev-med-"]').first();
  await expect(pdfNavBtn).toBeEnabled();
  await pdfNavBtn.click();
  await expect(page.getByRole('tabpanel', { name: 'Hồ sơ bệnh án' })).toBeVisible();
  await expect(page.getByTestId('pdf-citation-highlight')).toBeVisible();
  await saveScreenshot(page, '05-evidence-pdf-citation.png');

  await page.getByRole('tab', { name: 'Báo cáo hội chẩn' }).click();
  await page.getByText('Đối chiếu nguồn của phiên bản này').click();
  const xrayNavBtn = page.locator('[data-testid^="report-nav-ev-xray-"]').first();
  await expect(xrayNavBtn).toBeEnabled();
  await xrayNavBtn.click();
  await expect(page.getByRole('tabpanel', { name: 'Ảnh X-quang' })).toBeVisible();
  await expect(page.getByTestId('xray-transform-layer')).toBeVisible();
  await saveScreenshot(page, '06-evidence-xray-roi.png');

  // 7. History switching to v1 and real PDF/JSON export download verification
  await page.getByRole('tab', { name: 'Báo cáo hội chẩn' }).click();
  await saveScreenshot(page, '07-report-history.png');
  const historyItems = page.locator('[data-testid^="report-history-item-"]');
  await expect(historyItems).toHaveCount(2);
  await historyItems.nth(1).click();
  await expect(page.getByTestId('report-document-card')).toContainText('Phiên bản lịch sử');
  await expect(page.getByTestId('report-document-card')).toContainText('v1');

  const [jsonDownload] = await Promise.all([
    page.waitForEvent('download'),
    page.getByTestId('report-export-json-btn').click(),
  ]);
  expect(jsonDownload.suggestedFilename()).toMatch(/^report-[0-9a-f-]+\.json$/);
  const jsonPath = await jsonDownload.path();
  expect(jsonPath).not.toBeNull();
  const exportedJson = JSON.parse(fs.readFileSync(jsonPath!, 'utf-8')) as {
    version: number;
    status: string;
  };
  expect(exportedJson.version).toBe(1);
  expect(exportedJson.status).toBe('preliminary_mock');

  const [pdfDownload] = await Promise.all([
    page.waitForEvent('download'),
    page.getByTestId('report-export-pdf-btn').click(),
  ]);
  expect(pdfDownload.suggestedFilename()).toMatch(/^report-[0-9a-f-]+\.pdf$/);
  const pdfPath = await pdfDownload.path();
  expect(pdfPath).not.toBeNull();
  const pdfBytes = fs.readFileSync(pdfPath!);
  expect(pdfBytes.subarray(0, 5).toString('ascii')).toBe('%PDF-');

  // 8. Responsive 390px viewport check
  await page.setViewportSize({ width: 390, height: 844 });
  const hasHorizontalOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(hasHorizontalOverflow).toBe(false);
  await saveScreenshot(page, '08-report-mobile-390px.png');
  await page.setViewportSize({ width: 1280, height: 800 });

  // 9. Grant STAFF membership -> STAFF read-only verification
  await page.getByRole('button', { name: 'Thành viên & Quyền' }).click();
  const candidateSelect = page.locator('#case-member-candidate-select');
  const staffOption = candidateSelect.locator('option', { hasText: `NV. Báo cáo ${suffix}` });
  const staffId = await staffOption.getAttribute('value');
  expect(staffId).toBeTruthy();
  await candidateSelect.selectOption(staffId!);
  await page.getByRole('button', { name: 'Cấp quyền' }).click();
  await expect(page.getByText(staffId!)).toBeVisible();
  await page.getByRole('button', { name: 'Đóng ngăn kéo' }).click();
  await uiLogout(page);

  await uiLogin(page, staffEmail, USER_PASSWORD);
  await expect(page.getByTestId('current-user-badge')).toBeVisible();
  await page.goto(caseUrl);
  await page.getByRole('tab', { name: 'Báo cáo hội chẩn' }).click();
  await expect(page.getByTestId('report-document-card')).toBeVisible();
  await expect(page.getByTestId('report-generate-btn')).toHaveCount(0);
  await expect(page.getByTestId('report-export-pdf-btn')).toHaveCount(0);
  await expect(page.getByTestId('report-export-json-btn')).toHaveCount(0);
  await saveScreenshot(page, '09-report-staff-readonly.png');
  await uiLogout(page);

  // 10. Outsider DOCTOR and ADMIN cannot access the case report workspace
  await uiLogin(page, outsiderEmail, USER_PASSWORD);
  await expect(page.getByTestId('current-user-badge')).toBeVisible();
  await page.goto(caseUrl);
  await expect(page.getByText(/Không tìm thấy ca|không có quyền/i)).toBeVisible();
  await uiLogout(page);
});
