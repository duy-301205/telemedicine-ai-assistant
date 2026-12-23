import { expect, test, type Page } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '../..');
const PRIMARY_PDF = path.join(
  REPO_ROOT,
  'backend/app/modules/extraction/fixtures/synthetic_case_primary.pdf',
);
const ROTATED_PDF = path.join(
  REPO_ROOT,
  'backend/app/modules/extraction/fixtures/synthetic_case_rotated_crop.pdf',
);

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? '';
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? '';
const TEMP_PASSWORD = process.env.E2E_SYNTHETIC_TEMP_PASSWORD ?? 'Temp-MedRec-Pass-99!';
const USER_PASSWORD = process.env.E2E_SYNTHETIC_NEW_PASSWORD ?? 'Final-MedRec-Pass-99!';

function requireAdminCredentials() {
  test.skip(
    !ADMIN_EMAIL || !ADMIN_PASSWORD,
    'Set E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD for real-stack medical record E2E',
  );
}

/** Build a minimal valid 1-page PDF not present in the Mock AI fixture manifest. */
function buildNonFixturePdf(): Buffer {
  const streamContent = 'BT\n/F1 12 Tf\n72 720 Tm (Synthetic Non-Fixture PDF) Tj\nET\n';
  const objects = [
    '1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n',
    '2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n',
    '3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n',
    '4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n',
    `5 0 obj\n<< /Length ${Buffer.byteLength(streamContent, 'ascii')} >>\nstream\n${streamContent}endstream\nendobj\n`,
  ];
  let pdf = '%PDF-1.4\n';
  const offsets: number[] = [0];
  for (const obj of objects) {
    offsets.push(Buffer.byteLength(pdf, 'ascii'));
    pdf += obj;
  }
  const xrefPos = Buffer.byteLength(pdf, 'ascii');
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (let i = 1; i <= objects.length; i += 1) {
    pdf += `${String(offsets[i]).padStart(10, '0')} 00000 n \n`;
  }
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF\n`;
  return Buffer.from(pdf, 'ascii');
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
  const emailField = page.getByRole('textbox', { name: 'Email', exact: true });
  await emailField.fill(email);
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

test.describe('Feature 003 medical record E2E (Real Stack)', () => {
  test.beforeEach(() => {
    requireAdminCredentials();
  });

  test('executes full medical record case lifecycle, private PDF upload, Mock AI citations, rotation/crop, and authorization revocation', async ({
    page,
  }) => {
    test.setTimeout(120_000);
    const suffix = Date.now();
    const doctorAEmail = `doc.a.${suffix}@example.com`;
    const doctorBEmail = `doc.b.${suffix}@example.com`;
    const staffEmail = `staff.${suffix}@example.com`;

    // 1. ADMIN creates synthetic accounts and is denied clinical routes.
    await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole('link', { name: 'Quản lý ca bệnh' })).toHaveCount(0);

    await page.goto('/medical-record/cases');
    await expect(page).toHaveURL(/\/access-denied$/);

    await createAndOnboardUser(page, doctorAEmail, `BS. Alpha ${suffix}`, 'DOCTOR');
    await createAndOnboardUser(page, doctorBEmail, `BS. Beta ${suffix}`, 'DOCTOR');
    await createAndOnboardUser(page, staffEmail, `NV. Gamma ${suffix}`, 'STAFF');
    await uiLogout(page);

    // Activate all three clinical accounts via mandatory password change.
    await completeFirstLoginPasswordChange(page, doctorAEmail);
    await completeFirstLoginPasswordChange(page, doctorBEmail);
    await completeFirstLoginPasswordChange(page, staffEmail);

    // 2. DOCTOR A creates Case 1, uploads primary PDF, verifies 5 groups, citations, zoom, resize, and grants DOCTOR B.
    await uiLogin(page, doctorAEmail, USER_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await page.getByRole('link', { name: 'Quản lý ca bệnh' }).first().click();
    await expect(page).toHaveURL(/\/medical-record\/cases$/);

    await page.getByRole('button', { name: 'Tạo ca bệnh' }).click();
    const doctorCreateDialog = page.getByRole('dialog', { name: 'Tạo ca bệnh mới' });
    await doctorCreateDialog.getByRole('button', { name: 'Tạo ca bệnh' }).click();
    await expect(page).toHaveURL(/\/medical-record\/cases\/[0-9a-f-]+$/);
    const case1Url = page.url();
    const case1Id = case1Url.split('/').pop()!;

    // Reload and confirm case persistence in list and detail.
    await expect(page.getByRole('link', { name: 'Danh sách ca' })).toHaveCount(0);
    await page
      .getByRole('navigation', { name: 'Điều hướng chính' })
      .getByRole('link', { name: 'Quản lý ca bệnh' })
      .click();
    await expect(page).toHaveURL(/\/medical-record\/cases$/);
    await page.reload();
    const case1Link = page.locator(`a[href="/medical-record/cases/${case1Id}"]`).first();
    await expect(case1Link).toBeVisible();
    await case1Link.click();
    await expect(page).toHaveURL(case1Url);

    // Upload primary 2-page PDF.
    await page.locator('#medical-pdf-input').setInputFiles(PRIMARY_PDF);
    await page.getByRole('button', { name: 'Tải lên PDF' }).click();

    await expect(page.getByText('Đã có hồ sơ PDF')).toBeVisible({ timeout: 15_000 });
    await expect(page.locator('canvas.tm-pdf-canvas')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('Mock AI', { exact: true })).toBeVisible();

    // Verify 5 groups in exact order and missing group semantics.
    const groupHeadings = await page.getByRole('heading', { level: 3 }).allTextContents();
    expect(groupHeadings).toEqual([
      'Triệu chứng',
      'Tiền sử',
      'Thuốc',
      'Dị ứng',
      'Thời điểm xét nghiệm',
    ]);
    await expect(page.getByText('Chưa có dữ liệu')).toBeVisible();

    // Verify private storage: public root never serves application/pdf and unauthenticated API returns 401.
    const publicPdfCheck = await page.request.get('/nonexistent-private.pdf');
    expect(publicPdfCheck.headers()['content-type'] ?? '').not.toContain('application/pdf');
    const unauthApiCheck = await page.request.get(`/api/medical-record/cases/${case1Id}`);
    expect(unauthApiCheck.status()).toBe(401);

    // Click Page 1 citation and verify bounding box inside canvas.
    await page.getByRole('button', { name: 'Trang 1 — Xem nguồn' }).first().click();
    const highlight = page.getByTestId('pdf-citation-highlight');
    await expect(highlight).toBeVisible();
    const box1 = await highlight.boundingBox();
    const canvas1 = await page.locator('canvas.tm-pdf-canvas').boundingBox();
    expect(box1).not.toBeNull();
    expect(canvas1).not.toBeNull();
    expect(box1!.width).toBeGreaterThan(50);
    expect(box1!.height).toBeGreaterThan(8);
    expect(box1!.x).toBeGreaterThanOrEqual(canvas1!.x - 1);
    expect(box1!.x + box1!.width).toBeLessThanOrEqual(canvas1!.x + canvas1!.width + 2);

    // Click Page 2 citation -> switches to page 2 -> zoom in -> resize -> scales proportionally.
    await page.getByRole('button', { name: 'Trang 2 — Xem nguồn' }).first().click();
    await expect(page.getByText('Trang 2 / 2')).toBeVisible();
    await expect(highlight).toBeVisible();
    const box2Before = await highlight.boundingBox();
    expect(box2Before).not.toBeNull();

    await page.getByRole('button', { name: 'Phóng to' }).click();
    await expect(page.getByText('130%')).toBeVisible();
    await page.setViewportSize({ width: 900, height: 850 });
    await expect(highlight).toBeVisible();
    await expect
      .poll(async () => (await highlight.boundingBox())?.width ?? 0)
      .toBeGreaterThan(box2Before!.width * 1.1);
    await page.setViewportSize({ width: 1280, height: 900 });

    // Grant membership to DOCTOR B via Member Drawer.
    await page.getByRole('button', { name: 'Thành viên & Quyền' }).click();
    const candidateSelect = page.locator('#case-member-candidate-select');
    const betaOption = candidateSelect.locator('option', { hasText: `BS. Beta ${suffix}` });
    const betaId = await betaOption.getAttribute('value');
    expect(betaId).toBeTruthy();
    await candidateSelect.selectOption(betaId!);
    await page.getByRole('button', { name: 'Cấp quyền' }).click();
    await expect(page.getByText(betaId!)).toBeVisible();
    await page.getByRole('button', { name: 'Đóng ngăn kéo' }).click();
    await uiLogout(page);

    // 3. DOCTOR B accesses granted Case 1 (read-only membership, cannot manage access).
    await uiLogin(page, doctorBEmail, USER_PASSWORD);
    await expect(page.getByTestId('current-user-badge')).toBeVisible();
    await page.goto(case1Url);
    await expect(page.locator('canvas.tm-pdf-canvas')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole('button', { name: 'Thành viên & Quyền' })).toHaveCount(0);
    await uiLogout(page);

    // 4. DOCTOR A revokes DOCTOR B, and DOCTOR B is denied on subsequent request.
    await uiLogin(page, doctorAEmail, USER_PASSWORD);
    await expect(page.getByTestId('current-user-badge')).toBeVisible();
    await page.goto(case1Url);
    await page.getByRole('button', { name: 'Thành viên & Quyền' }).click();
    await expect(page.getByText(betaId!)).toBeVisible();
    await page.getByRole('button', { name: 'Thu hồi' }).click();
    await expect(page.getByText('Chưa có thành viên bổ sung')).toBeVisible();
    await page.getByRole('button', { name: 'Đóng ngăn kéo' }).click();
    await uiLogout(page);

    await uiLogin(page, doctorBEmail, USER_PASSWORD);
    await expect(page.getByTestId('current-user-badge')).toBeVisible();
    await page.goto(case1Url);
    await expect(
      page.getByText('Không tìm thấy ca hoặc bạn không có quyền truy cập.'),
    ).toBeVisible();
    await expect(page.locator('canvas.tm-pdf-canvas')).toHaveCount(0);
    await uiLogout(page);

    // 5. STAFF creates Case 2 with Rotate=90/CropBox fixture and Case 3 with non-fixture PDF.
    await uiLogin(page, staffEmail, USER_PASSWORD);
    await page.getByRole('link', { name: 'Quản lý ca bệnh' }).first().click();
    await expect(page).toHaveURL(/\/medical-record\/cases$/);

    await page.getByRole('button', { name: 'Tạo ca bệnh' }).click();
    const staffCreateDialog2 = page.getByRole('dialog', { name: 'Tạo ca bệnh mới' });
    const assigneeSelect2 = staffCreateDialog2.locator('#responsible-doctor-select');
    const alphaOption = assigneeSelect2.locator('option', { hasText: `BS. Alpha ${suffix}` });
    const alphaId = await alphaOption.getAttribute('value');
    expect(alphaId).toBeTruthy();
    await assigneeSelect2.selectOption(alphaId!);
    await staffCreateDialog2.getByRole('button', { name: 'Tạo ca bệnh' }).click();
    await expect(page).toHaveURL(/\/medical-record\/cases\/[0-9a-f-]+$/);
    const case2Url = page.url();

    await page.locator('#medical-pdf-input').setInputFiles(ROTATED_PDF);
    await page.getByRole('button', { name: 'Tải lên PDF' }).click();
    await expect(page.locator('canvas.tm-pdf-canvas')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('Penicillin - phat ban', { exact: true })).toBeVisible({
      timeout: 15_000,
    });

    // Click allergies citation on Rotate=90 + CropBox page -> vertical highlight (height > width).
    await page.getByRole('button', { name: 'Trang 1 — Xem nguồn' }).last().click();
    await expect(highlight).toBeVisible();
    const rotBox = await highlight.boundingBox();
    const rotCanvas = await page.locator('canvas.tm-pdf-canvas').boundingBox();
    expect(rotBox).not.toBeNull();
    expect(rotCanvas).not.toBeNull();
    expect(rotBox!.height).toBeGreaterThan(rotBox!.width);
    expect(rotBox!.x).toBeGreaterThanOrEqual(rotCanvas!.x - 1);
    expect(rotBox!.x + rotBox!.width).toBeLessThanOrEqual(rotCanvas!.x + rotCanvas!.width + 2);

    // Switch to new Case 3 -> no stale highlight or canvas, upload non-fixture PDF -> no_fixture.
    await page
      .getByRole('navigation', { name: 'Điều hướng chính' })
      .getByRole('link', { name: 'Quản lý ca bệnh' })
      .click();
    await expect(page).toHaveURL(/\/medical-record\/cases$/);
    await page.getByRole('button', { name: 'Tạo ca bệnh' }).click();
    const staffCreateDialog3 = page.getByRole('dialog', { name: 'Tạo ca bệnh mới' });
    await staffCreateDialog3.locator('#responsible-doctor-select').selectOption(alphaId!);
    await staffCreateDialog3.getByRole('button', { name: 'Tạo ca bệnh' }).click();
    await expect(page).toHaveURL(
      (u) => /\/medical-record\/cases\/[0-9a-f-]+$/.test(u.href) && u.href !== case2Url,
    );
    await expect(highlight).toHaveCount(0);

    await page.locator('#medical-pdf-input').setInputFiles({
      name: 'unknown_synthetic.pdf',
      mimeType: 'application/pdf',
      buffer: buildNonFixturePdf(),
    });
    await page.getByRole('button', { name: 'Tải lên PDF' }).click();
    await expect(page.locator('canvas.tm-pdf-canvas')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText('Không có dữ liệu Mock AI cho hồ sơ này')).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText('Chưa có dữ liệu')).toHaveCount(5);
    await expect(page.getByRole('button', { name: /Xem nguồn/ })).toHaveCount(0);
  });

  test('displays mocked Gemini extraction provenance, stale/last_attempt preservation, citation highlight, and 403 allowlist error without live Gemini calls', async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const suffix = `${Date.now()}-${Math.floor(Math.random() * 10000)}`;
    const doctorEmail = `e2e.gemini.${suffix}@example.com`;

    await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await createAndOnboardUser(page, doctorEmail, `BS. Gemini ${suffix}`, 'DOCTOR');
    await uiLogout(page);
    await completeFirstLoginPasswordChange(page, doctorEmail);

    await uiLogin(page, doctorEmail, USER_PASSWORD);
    await expect(page.getByTestId('current-user-badge')).toBeVisible();
    await page.getByRole('link', { name: 'Quản lý ca bệnh' }).first().click();
    await page.getByRole('button', { name: 'Tạo ca bệnh' }).click();
    await page
      .getByRole('dialog', { name: 'Tạo ca bệnh mới' })
      .getByRole('button', { name: 'Tạo ca bệnh' })
      .click();
    await expect(page).toHaveURL(/\/medical-record\/cases\/[0-9a-f-]+$/);
    const caseUrl = page.url();
    const caseId = caseUrl.split('/').pop()!;

    await page.locator('#medical-pdf-input').setInputFiles(PRIMARY_PDF);
    await page.getByRole('button', { name: 'Tải lên PDF' }).click();
    await expect(page.locator('canvas.tm-pdf-canvas')).toBeVisible({ timeout: 15_000 });

    // Intercept extraction endpoint with mocked Gemini payload (zero live Gemini requests).
    let docId = '';
    await page.route(
      `**/api/medical-record/cases/${caseId}/documents/*/extraction`,
      async (route) => {
        const req = route.request();
        const parts = req.url().split('/');
        docId = parts[parts.length - 2];
        if (req.method() === 'POST') {
          await route.fulfill({
            status: 403,
            contentType: 'application/json',
            body: JSON.stringify({
              code: 'EXTRACTION_NOT_ALLOWED',
              message: 'PDF is outside synthetic allowlist',
            }),
          });
          return;
        }
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            document_id: docId,
            source: 'gemini',
            configured_source: 'gemini',
            configuration_changed: false,
            stale: true,
            status: 'succeeded',
            provenance: {
              provider: 'gemini',
              pipeline_key: 'a'.repeat(64),
              model: 'gemini-3.5-flash-lite',
              prompt_version: 'extraction_v3',
            },
            last_attempt: {
              source: 'gemini',
              status: 'failed',
              error_code: 'EXTRACTION_TIMEOUT',
              pipeline_key: 'b'.repeat(64),
              model: 'gemini-3.5-flash-lite',
              prompt_version: 'extraction_v3',
              attempted_at: '2026-12-14T05:00:00Z',
            },
            groups: {
              symptoms: [
                {
                  value: 'Ho khan kéo dài 5 ngày',
                  citation: {
                    document_id: docId,
                    page: 1,
                    rect: { left: 0.1, top: 0.12, right: 0.5, bottom: 0.18 },
                    source_text: 'Trieu chung: Ho khan keo dai 5 ngay',
                  },
                },
              ],
              medical_history: [],
              medications: [],
              allergies: [],
              test_times: [],
            },
          }),
        });
      },
    );

    await page.reload();
    await expect(page.getByText(/Kết quả trích xuất này đã cũ/)).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText(/^Gemini AI/)).toHaveCount(0);
    await expect(
      page.getByText(/Lần xử lý gần nhất thất bại \(EXTRACTION_TIMEOUT\)/),
    ).toBeVisible();
    await expect(page.getByText('Ho khan kéo dài 5 ngày')).toBeVisible();

    await page.getByRole('button', { name: 'Trang 1 — Xem nguồn' }).first().click();
    await expect(page.getByTestId('pdf-citation-highlight')).toBeVisible();

    await page.getByRole('button', { name: 'Trích xuất lại' }).click();
    await expect(
      page.getByText(
        'Tài liệu PDF này chưa nằm trong danh sách hồ sơ tổng hợp được phép gửi sang Gemini AI.',
      ),
    ).toBeVisible();
    await expect(page.getByText('Ho khan kéo dài 5 ngày')).toBeVisible();
  });

  test('renders multi-region citations, OCR highlight, and partial acceptance separately from prior success (mocked extraction)', async ({
    page,
  }) => {
    test.setTimeout(90_000);
    const suffix = Date.now();
    const doctorEmail = `doc.f007.${suffix}@example.com`;

    await uiLogin(page, ADMIN_EMAIL, ADMIN_PASSWORD);
    await expect(page).toHaveURL(/\/$/);
    await createAndOnboardUser(page, doctorEmail, `BS. F007 ${suffix}`, 'DOCTOR');
    await uiLogout(page);

    await completeFirstLoginPasswordChange(page, doctorEmail);

    await uiLogin(page, doctorEmail, USER_PASSWORD);
    await expect(page.getByTestId('current-user-badge')).toBeVisible();
    await page.getByRole('link', { name: 'Quản lý ca bệnh' }).first().click();
    await page.getByRole('button', { name: 'Tạo ca bệnh' }).click();
    await page
      .getByRole('dialog', { name: 'Tạo ca bệnh mới' })
      .getByRole('button', { name: 'Tạo ca bệnh' })
      .click();
    await expect(page).toHaveURL(/\/medical-record\/cases\/[0-9a-f-]+$/);
    const caseId = page.url().split('/').pop()!;

    await page.locator('#medical-pdf-input').setInputFiles(PRIMARY_PDF);
    await page.getByRole('button', { name: 'Tải lên PDF' }).click();
    await expect(page.locator('canvas.tm-pdf-canvas')).toBeVisible({ timeout: 15_000 });

    await page.route(
      `**/api/medical-record/cases/${caseId}/documents/*/extraction`,
      async (route) => {
        const req = route.request();
        const parts = req.url().split('/');
        const docId = parts[parts.length - 2];
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            document_id: docId,
            source: 'gemini',
            status: 'succeeded',
            provenance: {
              provider: 'gemini',
              pipeline_key: 'mt1-v3',
              model: 'gemini-3.5-flash-lite',
              prompt_version: 'extraction_v4',
            },
            last_attempt: {
              source: 'gemini',
              status: 'failed',
              error_code: 'EXTRACTION_UNAVAILABLE',
              pipeline_key: 'mt1-v3',
              model: 'gemini-3.5-flash-lite',
              prompt_version: 'extraction_v4',
              attempted_at: '2026-12-18T08:00:00Z',
              partial: {
                groups: {
                  symptoms: [
                    {
                      value: 'Sốt 38.2 C (partial mới)',
                      citation: {
                        document_id: docId,
                        page: 1,
                        rect: { left: 0.1, top: 0.1, right: 0.3, bottom: 0.14 },
                        source_text: 'Sốt 38.2 C',
                        source_type: 'ocr',
                      },
                    },
                  ],
                  medical_history: [],
                  medications: [],
                  allergies: [],
                  test_times: [],
                },
                group_status: {
                  symptoms: 'documented',
                  medical_history: 'unverified',
                  medications: 'not_mentioned',
                  allergies: 'not_mentioned',
                  test_times: 'not_mentioned',
                },
              },
            },
            groups: {
              symptoms: [
                {
                  value: 'Ho khan 5 ngày và sốt nhẹ',
                  citation: {
                    document_id: docId,
                    page: 1,
                    rect: { left: 0.0967, top: 0.1325, right: 0.6, bottom: 0.155 },
                    source_text: 'Trieu chung: Ho khan keo dai 5 ngay',
                    source_type: 'native',
                  },
                  additional_citations: [
                    {
                      document_id: docId,
                      page: 2,
                      rect: { left: 0.0967, top: 0.0825, right: 0.5667, bottom: 0.105 },
                      source_text: 'Sốt nhẹ ghi nhận từ trang 2 (OCR)',
                      source_type: 'ocr',
                    },
                  ],
                },
              ],
              medical_history: [],
              medications: [],
              allergies: [],
              test_times: [],
            },
          }),
        });
      },
    );

    await page.reload();
    await expect(page.getByText('Kết quả thành công trước đó đang sử dụng')).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByText('Ho khan 5 ngày và sốt nhẹ')).toBeVisible();

    // Multi-region: expand sources, then click source 1 (page 1 native) and source 2 (page 2 OCR).
    await page.getByRole('button', { name: 'Xem nguồn (2)' }).click();
    await page.getByRole('button', { name: 'Nguồn 1 · Trang 1' }).click();
    await expect(page.getByText('Trang 1 / 2')).toBeVisible();
    await expect(page.getByTestId('pdf-citation-highlight')).toHaveAttribute(
      'data-source-type',
      'native',
    );

    await page.getByRole('button', { name: 'Nguồn 2 · Trang 2 (OCR)' }).click();
    await expect(page.getByText('Trang 2 / 2')).toBeVisible();
    await expect(page.getByTestId('pdf-citation-highlight')).toHaveAttribute(
      'data-source-type',
      'ocr',
    );
    await expect(page.getByTestId('pdf-citation-source-banner')).toContainText('Nguồn OCR');

    // Partial acceptance section is separated and shows unverified group.
    const partialSection = page.getByTestId('partial-extraction-section');
    await expect(partialSection).toBeVisible();
    await expect(partialSection).toContainText('Sốt 38.2 C (partial mới)');
    await expect(partialSection).toContainText('Chưa xác định được');
  });
});
