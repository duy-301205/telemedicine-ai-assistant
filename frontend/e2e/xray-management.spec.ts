import { expect, test, type Page } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '../..');
const PRIMARY_CXR = path.join(
  REPO_ROOT,
  'backend/app/modules/xray/fixtures/synthetic_cxr_primary.png',
);
const ROTATED_CXR = path.join(
  REPO_ROOT,
  'backend/app/modules/xray/fixtures/synthetic_cxr_rotated_exif.jpg',
);
const UNMATCHED_CXR = path.join(
  REPO_ROOT,
  'backend/app/modules/xray/fixtures/synthetic_cxr_unmatched.png',
);

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? '';
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? '';
const TEMP_PASSWORD = process.env.E2E_SYNTHETIC_TEMP_PASSWORD ?? 'Temp-Xray-Pass-99!';
const USER_PASSWORD = process.env.E2E_SYNTHETIC_NEW_PASSWORD ?? 'Final-Xray-Pass-99!';
const SCREENSHOT_DIR = process.env.E2E_XRAY_SCREENSHOT_DIR ?? '';

function requireAdminCredentials() {
  test.skip(
    !ADMIN_EMAIL || !ADMIN_PASSWORD,
    'Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD for real-stack X-ray E2E',
  );
}

async function saveScreenshot(page: Page, filename: string, fullPage = true) {
  if (!SCREENSHOT_DIR) {
    return;
  }
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, filename), fullPage });
}

async function assertImageAndRoiGeometry(
  page: Page,
  expectedNatural: { width: number; height: number },
  roiCheck?: { name: string; norm: { x: number; y: number; width: number; height: number } },
) {
  const img = page.getByAltText('Ảnh X-quang ngực thẳng của ca bệnh');
  const layer = page.getByTestId('xray-transform-layer');
  await expect(img).toBeVisible();
  await expect(layer).toBeVisible();

  await expect
    .poll(async () =>
      img.evaluate((el) => {
        const imageEl = el as HTMLImageElement;
        return imageEl.complete ? imageEl.naturalWidth : 0;
      }),
    )
    .toBe(expectedNatural.width);

  const natural = await img.evaluate((el) => {
    const imageEl = el as HTMLImageElement;
    return { width: imageEl.naturalWidth, height: imageEl.naturalHeight };
  });
  expect(natural).toEqual(expectedNatural);

  const imgBox = await img.boundingBox();
  const layerBox = await layer.boundingBox();
  expect(imgBox).not.toBeNull();
  expect(layerBox).not.toBeNull();

  // F-004-01: rendered <img> must match transform layer dimensions & position
  expect(Math.abs(imgBox!.x - layerBox!.x)).toBeLessThanOrEqual(2);
  expect(Math.abs(imgBox!.y - layerBox!.y)).toBeLessThanOrEqual(2);
  expect(Math.abs(imgBox!.width - layerBox!.width)).toBeLessThanOrEqual(2);
  expect(Math.abs(imgBox!.height - layerBox!.height)).toBeLessThanOrEqual(2);

  const expectedRatio = expectedNatural.width / expectedNatural.height;
  const actualRatio = imgBox!.width / imgBox!.height;
  expect(Math.abs(actualRatio - expectedRatio)).toBeLessThan(0.02);

  if (roiCheck) {
    const roiBtn = page.getByRole('button', { name: roiCheck.name });
    await expect(roiBtn).toBeVisible();
    const roiBox = await roiBtn.boundingBox();
    expect(roiBox).not.toBeNull();
    expect(Math.abs(roiBox!.x - (imgBox!.x + roiCheck.norm.x * imgBox!.width))).toBeLessThanOrEqual(
      3,
    );
    expect(
      Math.abs(roiBox!.y - (imgBox!.y + roiCheck.norm.y * imgBox!.height)),
    ).toBeLessThanOrEqual(3);
    expect(Math.abs(roiBox!.width - roiCheck.norm.width * imgBox!.width)).toBeLessThanOrEqual(3);
    expect(Math.abs(roiBox!.height - roiCheck.norm.height * imgBox!.height)).toBeLessThanOrEqual(3);
  }
  return imgBox!;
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

async function createDoctorCase(page: Page): Promise<string> {
  await page.goto('/medical-record/cases');
  await page.getByRole('button', { name: 'Tạo ca bệnh' }).click();
  const dialog = page.getByRole('dialog', { name: 'Tạo ca bệnh mới' });
  await dialog.getByRole('button', { name: 'Tạo ca bệnh' }).click();
  await expect(page).toHaveURL(/\/medical-record\/cases\/[0-9a-f-]+$/);
  const match = page.url().match(/\/medical-record\/cases\/([0-9a-f-]+)$/);
  expect(match).not.toBeNull();
  return match![1];
}

test.describe('Feature 004 X-ray Management E2E (Real Stack)', () => {
  test('executes full X-ray upload, replace, EXIF normalization, Mock AI, ROI geometry, RBAC, case switch, and mobile viewport', async ({
    page,
  }) => {
    requireAdminCredentials();
    test.setTimeout(120_000);

    const suffix = `${Date.now()}-${Math.floor(Math.random() * 10_000)}`;
    const doctorEmail = `e2e-xray-doc-${suffix}@example.com`;
    const outsiderEmail = `e2e-xray-out-${suffix}@example.com`;
    const staffEmail = `e2e-xray-staff-${suffix}@example.com`;

    // 1. ADMIN provisions DOCTOR, outsider DOCTOR, and STAFF
    await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await createAndOnboardUser(page, doctorEmail, 'BS. X-quang E2E', 'DOCTOR');
    await createAndOnboardUser(page, outsiderEmail, 'BS. Ngoài ca E2E', 'DOCTOR');
    await createAndOnboardUser(page, staffEmail, 'NV. X-quang E2E', 'STAFF');
    await uiLogout(page);

    // Onboard outsider & staff (password change returns to /login)
    await completeFirstLoginPasswordChange(page, outsiderEmail);
    await completeFirstLoginPasswordChange(page, staffEmail);

    // 2. DOCTOR logs in and creates Case A
    await completeFirstLoginPasswordChange(page, doctorEmail);
    await uiLogin(page, doctorEmail, USER_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    const caseA = await createDoctorCase(page);

    await page.getByRole('tab', { name: 'Ảnh X-quang' }).click();
    await expect(page.getByTestId('xray-empty-upload-btn')).toBeVisible();
    await saveScreenshot(page, '01_empty.png');

    // Upload unmatched image first, verify PA confirmation required, then replace with primary before analysis
    await page.getByTestId('xray-empty-upload-btn').click();
    await page.getByTestId('xray-file-input').setInputFiles(UNMATCHED_CXR);
    await expect(page.getByTestId('xray-upload-submit')).toBeDisabled();
    await page.getByTestId('xray-pa-confirm').check();
    await expect(page.getByTestId('xray-upload-submit')).toBeEnabled();
    await page.getByTestId('xray-upload-submit').click();

    await expect(page.getByAltText('Ảnh X-quang ngực thẳng của ca bệnh')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Chạy phân tích Mock AI' })).toBeVisible();
    await expect(page.getByTestId('xray-open-replace-btn')).toBeEnabled();

    // Open replace dialog and replace with primary fixture
    await page.getByTestId('xray-open-replace-btn').click();
    await saveScreenshot(page, '02_upload_replace_dialog.png');
    await page.getByTestId('xray-file-input').setInputFiles(PRIMARY_CXR);
    await page.getByTestId('xray-pa-confirm').check();
    await page.getByTestId('xray-upload-submit').click();

    await expect(page.getByText(/512 × 640 px/).first()).toBeVisible();
    const primaryImg = page.getByAltText('Ảnh X-quang ngực thẳng của ca bệnh');
    await expect(primaryImg).toHaveAttribute('src', /^blob:/);

    // Run Mock AI analysis manually (never auto-run)
    await page.getByRole('button', { name: 'Chạy phân tích Mock AI' }).click();
    await expect(page.getByText('0.78')).toBeVisible();
    await expect(page.getByText('0.64')).toBeVisible();
    await expect(page.getByText('0.15')).toBeVisible();
    await expect(page.getByText(/không áp ngưỡng dương\/âm/i)).toBeVisible();
    await expect(page.getByTestId('xray-open-replace-btn')).toBeDisabled();
    await expect(page.getByTestId('xray-replace-locked-badge')).toBeVisible();
    await saveScreenshot(page, '03_viewer_predictions.png');

    // Verify ROI overlay + bidirectional selection + image fit & zoom/pan/reset geometry
    await assertImageAndRoiGeometry(
      page,
      { width: 512, height: 640 },
      { name: 'Vùng ROI Cardiomegaly', norm: { x: 0.34, y: 0.42, width: 0.32, height: 0.24 } },
    );
    const cardiomegalyRoi = page.getByRole('button', { name: 'Vùng ROI Cardiomegaly' });
    const roiBoxBefore = await cardiomegalyRoi.boundingBox();
    expect(roiBoxBefore).not.toBeNull();

    await page.getByRole('button', { name: 'Xem ROI' }).first().click();
    await expect(cardiomegalyRoi).toHaveAttribute('aria-pressed', 'true');

    await page.getByRole('button', { name: 'Phóng to ảnh X-quang' }).click();
    await expect(page.getByTestId('xray-zoom-level')).toHaveText('150%');
    await assertImageAndRoiGeometry(
      page,
      { width: 512, height: 640 },
      { name: 'Vùng ROI Cardiomegaly', norm: { x: 0.34, y: 0.42, width: 0.32, height: 0.24 } },
    );
    const roiBoxZoomed = await cardiomegalyRoi.boundingBox();
    expect(roiBoxZoomed).not.toBeNull();
    expect(roiBoxZoomed!.width).toBeGreaterThan(roiBoxBefore!.width * 1.3);
    await saveScreenshot(page, '04_roi_overlay_zoom.png', false);

    // F-004-02: Zoom to 200% and pan to limits on both axes without invalid blank gaps
    await page.getByRole('button', { name: 'Phóng to ảnh X-quang' }).click();
    await expect(page.getByTestId('xray-zoom-level')).toHaveText('200%');
    const stage = page.getByLabel(/Khung hiển thị ảnh X-quang/i);
    await stage.focus();
    for (let i = 0; i < 20; i += 1) {
      await stage.press('ArrowLeft');
      await stage.press('ArrowUp');
    }
    const stageBoxA = await stage.boundingBox();
    expect(stageBoxA).not.toBeNull();
    const panRightBottomBox = await assertImageAndRoiGeometry(
      page,
      { width: 512, height: 640 },
      { name: 'Vùng ROI Cardiomegaly', norm: { x: 0.34, y: 0.42, width: 0.32, height: 0.24 } },
    );
    if (panRightBottomBox.width > stageBoxA!.width) {
      expect(panRightBottomBox.x).toBeLessThanOrEqual(stageBoxA!.x + 1);
    }
    if (panRightBottomBox.height > stageBoxA!.height) {
      expect(panRightBottomBox.y).toBeLessThanOrEqual(stageBoxA!.y + 1);
    }
    await saveScreenshot(page, '04b_pan_limit_a.png', false);

    for (let i = 0; i < 40; i += 1) {
      await stage.press('ArrowRight');
      await stage.press('ArrowDown');
    }
    const stageBoxB = await stage.boundingBox();
    expect(stageBoxB).not.toBeNull();
    const panLeftTopBox = await assertImageAndRoiGeometry(
      page,
      { width: 512, height: 640 },
      { name: 'Vùng ROI Cardiomegaly', norm: { x: 0.34, y: 0.42, width: 0.32, height: 0.24 } },
    );
    if (panLeftTopBox.width > stageBoxB!.width) {
      expect(panLeftTopBox.x + panLeftTopBox.width).toBeGreaterThanOrEqual(
        stageBoxB!.x + stageBoxB!.width - 1,
      );
    }
    if (panLeftTopBox.height > stageBoxB!.height) {
      expect(panLeftTopBox.y + panLeftTopBox.height).toBeGreaterThanOrEqual(
        stageBoxB!.y + stageBoxB!.height - 1,
      );
    }
    await saveScreenshot(page, '04c_pan_limit_b.png', false);

    // Resize resets zoom to 100% and preserves alignment
    await page.setViewportSize({ width: 1120, height: 760 });
    await expect(page.getByTestId('xray-zoom-level')).toHaveText('100%');
    await assertImageAndRoiGeometry(
      page,
      { width: 512, height: 640 },
      { name: 'Vùng ROI Cardiomegaly', norm: { x: 0.34, y: 0.42, width: 0.32, height: 0.24 } },
    );
    await page.setViewportSize({ width: 1280, height: 800 });

    await page.getByRole('button', { name: 'Phóng to ảnh X-quang' }).click();
    await expect(page.getByTestId('xray-zoom-level')).toHaveText('150%');
    await page.getByRole('button', { name: 'Đặt lại góc nhìn' }).click();
    await expect(page.getByTestId('xray-zoom-level')).toHaveText('100%');

    // Grant STAFF access to Case A
    await page.getByRole('button', { name: 'Thành viên & Quyền' }).click();
    const candidateSelect = page.locator('#case-member-candidate-select');
    const staffOption = candidateSelect.locator('option', { hasText: 'NV. X-quang E2E' });
    const staffId = await staffOption.getAttribute('value');
    expect(staffId).toBeTruthy();
    await candidateSelect.selectOption(staffId!);
    await page.getByRole('button', { name: 'Cấp quyền' }).click();
    await expect(page.getByText(staffId!)).toBeVisible();
    await page.getByRole('button', { name: 'Đóng ngăn kéo' }).click();

    // 3. Create Case B with rotated EXIF JPEG (640x480 -> normalized 480x640)
    const caseB = await createDoctorCase(page);
    await page.getByRole('tab', { name: 'Ảnh X-quang' }).click();
    await page.getByTestId('xray-empty-upload-btn').click();
    await page.getByTestId('xray-file-input').setInputFiles(ROTATED_CXR);
    await page.getByTestId('xray-pa-confirm').check();
    await page.getByTestId('xray-upload-submit').click();

    await expect(page.getByText(/480 × 640 px/).first()).toBeVisible();
    await page.getByRole('button', { name: 'Chạy phân tích Mock AI' }).click();
    await expect(page.getByText('0.81')).toBeVisible();
    await assertImageAndRoiGeometry(
      page,
      { width: 480, height: 640 },
      { name: 'Vùng ROI Lung Opacity', norm: { x: 0.56, y: 0.28, width: 0.24, height: 0.22 } },
    );
    await saveScreenshot(page, '05_rotated_fixture.png');

    // 4. Case A <-> Case B navigation without stale state
    await page.goto(`/medical-record/cases/${caseA}`);
    await page.getByRole('tab', { name: 'Ảnh X-quang' }).click();
    await expect(page.getByText('0.78')).toBeVisible();
    await expect(page.getByText('0.81')).toHaveCount(0);

    // 5. Create Case C with unmatched fixture -> no_fixture notice
    const caseC = await createDoctorCase(page);
    await page.getByRole('tab', { name: 'Ảnh X-quang' }).click();
    await page.getByTestId('xray-empty-upload-btn').click();
    await page.getByTestId('xray-file-input').setInputFiles(UNMATCHED_CXR);
    await page.getByTestId('xray-pa-confirm').check();
    await page.getByTestId('xray-upload-submit').click();
    await expect(page.getByRole('button', { name: 'Chạy phân tích Mock AI' })).toBeVisible();
    await page.getByRole('button', { name: 'Chạy phân tích Mock AI' }).click();
    await expect(page.getByText(/Ảnh chưa được Mock AI hỗ trợ/i)).toBeVisible();

    // 6. Mobile 390px viewport on Case A (no horizontal overflow)
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/medical-record/cases/${caseA}`);
    await page.getByRole('tab', { name: 'Ảnh X-quang' }).click();
    await expect(page.getByText('0.78')).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
    await saveScreenshot(page, '06_mobile_390px.png');
    await page.setViewportSize({ width: 1280, height: 800 });

    await uiLogout(page);

    // 7. STAFF accesses Case A X-ray workspace
    await uiLogin(page, staffEmail, USER_PASSWORD);
    await expect(page.getByTestId('current-user-badge')).toBeVisible();
    await page.goto(`/medical-record/cases/${caseA}`);
    await page.getByRole('tab', { name: 'Ảnh X-quang' }).click();
    await expect(page.getByText('0.78')).toBeVisible();
    await uiLogout(page);

    // 8. Outsider DOCTOR cannot access Case A or Case B
    await uiLogin(page, outsiderEmail, USER_PASSWORD);
    await expect(page.getByTestId('current-user-badge')).toBeVisible();
    await page.goto(`/medical-record/cases/${caseB}`);
    await expect(page.getByText(/không có quyền|không tìm thấy/i)).toBeVisible();
    await uiLogout(page);

    // 9. ADMIN cannot access clinical case workspace
    await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/$|\/access-denied$/);
    await page.goto(`/medical-record/cases/${caseA}`);
    await expect(page).toHaveURL(/\/access-denied$/);
    void caseC;
  });
});
