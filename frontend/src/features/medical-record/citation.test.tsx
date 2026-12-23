import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { TokenResponse, User } from '../authentication/apiClient';
import { CaseDetailPage } from './CaseDetailPage';
import { formatMedicalRecordError } from './apiClient';
import { ApiClientError } from '../authentication/apiClient';
import {
  FIXTURE_CASE_DETAIL_WITH_DOC,
  FIXTURE_CASE_ID,
  FIXTURE_DOC_ID,
  FIXTURE_EXTRACTION_FAILED,
  FIXTURE_EXTRACTION_NO_FIXTURE,
  FIXTURE_EXTRACTION_NOT_STARTED,
  FIXTURE_EXTRACTION_SUCCESS,
} from './fixtures';

const destroySpy = vi.fn().mockResolvedValue(undefined);
const cleanupSpy = vi.fn().mockResolvedValue(undefined);
const cancelSpy = vi.fn();
const caseBGetPageSpy = vi.fn();

vi.mock('pdfjs-dist', () => {
  return {
    GlobalWorkerOptions: { workerSrc: '' },
    getDocument: vi.fn(({ data }: { data: Uint8Array }) => {
      const isOnePage = data.length >= 5 && data[4] === 1;
      const totalPages = data[4] || 2;
      return {
        promise: Promise.resolve({
          numPages: totalPages,
          getPage: vi.fn(async (pageNumber: number) => {
            if (isOnePage) {
              caseBGetPageSpy(pageNumber);
              if (pageNumber > totalPages) {
                throw new Error(`Invalid page request: ${pageNumber}`);
              }
            }
            return {
              pageNumber,
              getViewport: ({ scale }: { scale: number }) => ({
                width: 600 * scale,
                height: 800 * scale,
              }),
              render: () => ({
                promise: Promise.resolve(),
                cancel: cancelSpy,
              }),
            };
          }),
          cleanup: cleanupSpy,
        }),
        destroy: destroySpy,
      };
    }),
  };
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

const DOCTOR_USER: User = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'doctor@example.com',
  display_name: 'BS. Viewer',
  role: 'DOCTOR',
  status: 'ACTIVE',
  must_change_password: false,
};

function createAuthFetch(
  routes: (url: string, init?: RequestInit) => Response | Promise<Response>,
  pageCount = 2,
) {
  const token: TokenResponse = {
    session_id: 'sess-v',
    access_token: 'synthetic-jwt',
    token_type: 'Bearer',
    expires_in: 900,
    must_change_password: false,
  };
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    if (url === '/api/auth/refresh') {
      return jsonResponse(token);
    }
    if (url === '/api/auth/me') {
      return jsonResponse(DOCTOR_USER);
    }
    if (url === `/api/medical-record/cases/${FIXTURE_CASE_ID}`) {
      return jsonResponse({
        ...FIXTURE_CASE_DETAIL_WITH_DOC,
        document: { ...FIXTURE_CASE_DETAIL_WITH_DOC.document, page_count: pageCount },
        can_manage_access: false,
      });
    }
    if (
      url === `/api/medical-record/cases/${FIXTURE_CASE_ID}/documents/${FIXTURE_DOC_ID}/content`
    ) {
      return new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46, pageCount]), {
        status: 200,
        headers: { 'Content-Type': 'application/pdf', 'Cache-Control': 'no-store' },
      });
    }
    return routes(url, init);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

describe('PDF Viewer, Structured Panel, and Click-to-Citation (T017 & T023)', () => {
  beforeEach(() => {
    destroySpy.mockClear();
    cleanupSpy.mockClear();
    cancelSpy.mockClear();
    caseBGetPageSpy.mockClear();
    HTMLCanvasElement.prototype.getContext = vi.fn(() => ({
      setTransform: vi.fn(),
    })) as unknown as typeof HTMLCanvasElement.prototype.getContext;
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders 5 groups with Mock AI label, navigates page on citation click, and scales highlight on zoom', async () => {
    const fetchFn = createAuthFetch((url) => {
      if (url.endsWith('/extraction')) {
        return jsonResponse(FIXTURE_EXTRACTION_SUCCESS);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText('Mock AI')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Danh sách ca' })).not.toBeInTheDocument();
    expect(
      await screen.findByRole('heading', { level: 3, name: 'Triệu chứng' }),
    ).toBeInTheDocument();
    const headings = screen.getAllByRole('heading', { level: 3 }).map((el) => el.textContent);
    expect(headings).toEqual(['Triệu chứng', 'Tiền sử', 'Thuốc', 'Dị ứng', 'Thời điểm xét nghiệm']);
    expect(screen.getByText('Chưa có dữ liệu')).toBeInTheDocument();

    // Click page 2 citation ("Paracetamol 500mg khi sốt").
    const page2Buttons = await screen.findAllByRole('button', { name: 'Trang 2 — Xem nguồn' });
    fireEvent.click(page2Buttons[0]);

    await waitFor(() => {
      expect(screen.getByText('Trang 2 / 2')).toBeInTheDocument();
    });
    const highlight = await screen.findByTestId('pdf-citation-highlight');
    const initialLeft = Number.parseFloat(highlight.style.left);
    expect(initialLeft).toBeCloseTo(0.0967 * 600 * 1.1, 1);

    // Zoom in (+0.2 -> 1.3) and verify highlight scales proportionally.
    fireEvent.click(screen.getByRole('button', { name: 'Phóng to' }));
    await waitFor(() => {
      expect(screen.getByText('130%')).toBeInTheDocument();
    });
    const zoomedHighlight = await screen.findByTestId('pdf-citation-highlight');
    expect(Number.parseFloat(zoomedHighlight.style.left)).toBeCloseTo(0.0967 * 600 * 1.3, 1);

    unmount();
    expect(destroySpy).toHaveBeenCalled();
    expect(cleanupSpy).toHaveBeenCalled();
  });

  it('distinguishes no_fixture from failed and retries failed extraction without re-uploading PDF', async () => {
    let postAttempt = 0;
    const fetchFn = createAuthFetch((url, init) => {
      if (url.endsWith('/extraction')) {
        if (init?.method === 'POST') {
          postAttempt += 1;
          if (postAttempt === 1) {
            return jsonResponse({ code: 'EXTRACTION_UNAVAILABLE', message: 'Down' }, 503);
          }
          return jsonResponse(FIXTURE_EXTRACTION_NO_FIXTURE);
        }
        return jsonResponse(
          postAttempt === 0 ? FIXTURE_EXTRACTION_NOT_STARTED : FIXTURE_EXTRACTION_FAILED,
        );
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText(/EXTRACTION_UNAVAILABLE/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Thử xử lý lại' }));

    expect(await screen.findByText('Không có dữ liệu Mock AI cho hồ sơ này')).toBeInTheDocument();
    expect(screen.getAllByText('Chưa có dữ liệu')).toHaveLength(5);
  });

  it('resets currentPage and activeCitation when navigating directly from a 2-page case to a 1-page case without unmounting', async () => {
    const caseBId = '33333333-3333-4333-8333-333333333333';
    const docBId = '44444444-4444-4444-8444-444444444444';
    const fetchFn = createAuthFetch((url) => {
      if (
        url ===
        `/api/medical-record/cases/${FIXTURE_CASE_ID}/documents/${FIXTURE_DOC_ID}/extraction`
      ) {
        return jsonResponse(FIXTURE_EXTRACTION_SUCCESS);
      }
      if (url === `/api/medical-record/cases/${caseBId}`) {
        return jsonResponse({
          id: caseBId,
          created_at: '2026-12-05T10:00:00Z',
          can_manage_access: false,
          document: {
            id: docBId,
            case_id: caseBId,
            original_filename: 'single_page.pdf',
            size_bytes: 512,
            page_count: 1,
            uploaded_at: '2026-12-05T10:01:00Z',
          },
        });
      }
      if (url === `/api/medical-record/cases/${caseBId}/documents/${docBId}/content`) {
        return new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x01]), {
          status: 200,
          headers: { 'Content-Type': 'application/pdf', 'Cache-Control': 'no-store' },
        });
      }
      if (url === `/api/medical-record/cases/${caseBId}/documents/${docBId}/extraction`) {
        return jsonResponse({
          ...FIXTURE_EXTRACTION_NO_FIXTURE,
          document_id: docBId,
        });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Link to={`/medical-record/cases/${caseBId}`}>Chuyển sang ca B</Link>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    const page2Buttons = await screen.findAllByRole('button', { name: 'Trang 2 — Xem nguồn' });
    fireEvent.click(page2Buttons[0]);
    await waitFor(() => {
      expect(screen.getByText('Trang 2 / 2')).toBeInTheDocument();
    });
    expect(await screen.findByTestId('pdf-citation-highlight')).toBeInTheDocument();

    // Navigate directly to Case B (1-page PDF) without unmounting CaseDetailPage.
    fireEvent.click(screen.getByRole('link', { name: 'Chuyển sang ca B' }));

    expect(await screen.findByText('Trang 1 / 1')).toBeInTheDocument();
    expect(await screen.findByText('Không có dữ liệu Mock AI cho hồ sơ này')).toBeInTheDocument();
    expect(caseBGetPageSpy).toHaveBeenCalledWith(1);
    expect(caseBGetPageSpy).not.toHaveBeenCalledWith(2);
    expect(screen.queryByTestId('pdf-citation-highlight')).not.toBeInTheDocument();
    expect(screen.queryByText(/Không thể hiển thị trang PDF này/)).not.toBeInTheDocument();
  });

  it('ignores stale upload callback from Case A after navigating to Case B (F-004)', async () => {
    const caseAId = '55555555-5555-4555-8555-555555555555';
    const docAId = '66666666-6666-4666-8666-666666666666';
    const caseBId = '77777777-7777-4777-8777-777777777777';

    let resolveUpload!: (res: Response) => void;
    const uploadDeferred = new Promise<Response>((resolve) => {
      resolveUpload = resolve;
    });

    const fetchFn = createAuthFetch((url, init) => {
      if (url === `/api/medical-record/cases/${caseAId}`) {
        return jsonResponse({
          id: caseAId,
          created_at: '2026-12-05T09:00:00Z',
          can_manage_access: false,
          document: null,
        });
      }
      if (url === `/api/medical-record/cases/${caseAId}/documents` && init?.method === 'POST') {
        return uploadDeferred;
      }
      if (url === `/api/medical-record/cases/${caseBId}`) {
        return jsonResponse({
          id: caseBId,
          created_at: '2026-12-05T10:00:00Z',
          can_manage_access: false,
          document: null,
        });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${caseAId}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Link to={`/medical-record/cases/${caseBId}`}>Chuyển sang ca B</Link>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    const input = await screen.findByLabelText('Chọn tệp PDF hồ sơ');
    const pdfFile = new File(['%PDF-1.7\n%synthetic'], 'case_a.pdf', {
      type: 'application/pdf',
    });
    fireEvent.change(input, { target: { files: [pdfFile] } });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Tải lên PDF' })).not.toBeDisabled();
    });

    // Start upload for Case A and keep it pending.
    fireEvent.click(screen.getByRole('button', { name: 'Tải lên PDF' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Đang tải lên...' })).toBeDisabled();
    });

    // Navigate directly to Case B and wait for Case B detail to load.
    fireEvent.click(screen.getByRole('link', { name: 'Chuyển sang ca B' }));
    expect(await screen.findByText(new RegExp(caseBId))).toBeInTheDocument();
    expect(screen.getByText('Chưa có PDF')).toBeInTheDocument();

    // Now resolve Case A's pending upload.
    resolveUpload(
      jsonResponse(
        {
          id: docAId,
          case_id: caseAId,
          original_filename: 'case_a.pdf',
          size_bytes: 2048,
          page_count: 1,
          uploaded_at: '2026-12-05T09:05:00Z',
        },
        201,
      ),
    );

    // Wait a tick and verify Case B remains clean without Case A's document, viewer, extraction, or error.
    await waitFor(() => {
      expect(screen.getByText(new RegExp(caseBId))).toBeInTheDocument();
    });
    expect(screen.getByText('Chưa có PDF')).toBeInTheDocument();
    expect(screen.queryByText('Đã có hồ sơ PDF')).not.toBeInTheDocument();
    expect(screen.queryByText(/case_a\.pdf/)).not.toBeInTheDocument();
    expect(screen.queryByTestId('pdf-citation-highlight')).not.toBeInTheDocument();
    expect(screen.queryByText('Mock AI')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('renders Gemini AI provenance, stale warning, preserved results on failed last_attempt, and citation highlight', async () => {
    const geminiResult = {
      ...FIXTURE_EXTRACTION_SUCCESS,
      source: 'gemini',
      configured_source: 'gemini',
      configuration_changed: false,
      stale: true,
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
    };
    const refreshedSuccess = {
      ...FIXTURE_EXTRACTION_SUCCESS,
      source: 'gemini',
      configured_source: 'gemini',
      configuration_changed: false,
      stale: false,
      provenance: geminiResult.provenance,
      last_attempt: {
        ...geminiResult.last_attempt,
        status: 'succeeded',
        error_code: null,
      },
    };
    let postCalled = false;
    const fetchFn = createAuthFetch((url, init) => {
      if (
        url ===
        `/api/medical-record/cases/${FIXTURE_CASE_ID}/documents/${FIXTURE_DOC_ID}/extraction`
      ) {
        if (init?.method === 'POST') {
          postCalled = true;
          return jsonResponse(refreshedSuccess);
        }
        return jsonResponse(geminiResult);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Kết quả trích xuất này đã cũ/)).toBeInTheDocument();
    expect(screen.queryByText(/^Gemini AI/)).not.toBeInTheDocument();
    expect(
      screen.getByText(/Lần xử lý gần nhất thất bại \(EXTRACTION_TIMEOUT\)/),
    ).toBeInTheDocument();
    expect(screen.getByText('Ho khan kéo dài 5 ngày')).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole('button', { name: 'Trang 2 — Xem nguồn' })[0]);
    expect(await screen.findByTestId('pdf-citation-highlight')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Trích xuất lại' }));
    await waitFor(() => expect(postCalled).toBe(true));
    expect(screen.queryByText(/Kết quả trích xuất này đã cũ/)).not.toBeInTheDocument();
  });

  it('hides retry button on preserved result when last_attempt error_code is non-retryable', async () => {
    const nonRetryableResult = {
      ...FIXTURE_EXTRACTION_SUCCESS,
      source: 'gemini',
      configured_source: 'gemini',
      configuration_changed: false,
      stale: false,
      provenance: {
        provider: 'gemini',
        pipeline_key: 'a'.repeat(64),
        model: 'gemini-3.5-flash-lite',
        prompt_version: 'extraction_v3',
      },
      last_attempt: {
        source: 'gemini',
        status: 'failed',
        error_code: 'EXTRACTION_CONFIG',
        pipeline_key: 'b'.repeat(64),
        model: 'gemini-3.5-flash-lite',
        prompt_version: 'extraction_v3',
        attempted_at: '2026-12-14T05:00:00Z',
      },
    };
    const fetchFn = createAuthFetch((url) => {
      if (
        url ===
        `/api/medical-record/cases/${FIXTURE_CASE_ID}/documents/${FIXTURE_DOC_ID}/extraction`
      ) {
        return jsonResponse(nonRetryableResult);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(
      await screen.findByText(/Lần xử lý gần nhất thất bại \(EXTRACTION_CONFIG\)/),
    ).toBeInTheDocument();
    expect(screen.getByText('Ho khan kéo dài 5 ngày')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Thử xử lý lại' })).not.toBeInTheDocument();
  });

  it('shows configuration_changed banner and does not treat 403 EXTRACTION_NOT_ALLOWED as case access loss', async () => {
    const mockStoredWithGeminiConfigured = {
      ...FIXTURE_EXTRACTION_SUCCESS,
      source: 'mock',
      configured_source: 'gemini',
      configuration_changed: true,
      stale: false,
      provenance: {
        provider: 'mock',
        pipeline_key: null,
        model: null,
        prompt_version: null,
      },
    };
    const fetchFn = createAuthFetch((url, init) => {
      if (
        url ===
        `/api/medical-record/cases/${FIXTURE_CASE_ID}/documents/${FIXTURE_DOC_ID}/extraction`
      ) {
        if (init?.method === 'POST') {
          return jsonResponse(
            { code: 'EXTRACTION_NOT_ALLOWED', message: 'Not in synthetic allowlist' },
            403,
          );
        }
        return jsonResponse(mockStoredWithGeminiConfigured);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(
      await screen.findByText(/Cấu hình trích xuất hiện tại \(Gemini AI\) khác với nguồn/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cập nhật theo cấu hình mới' }));

    expect(
      await screen.findByText(
        'Tài liệu PDF này chưa nằm trong danh sách hồ sơ tổng hợp được phép gửi sang Gemini AI.',
      ),
    ).toBeInTheDocument();
    // Preserved Mock AI result remains visible and user stays on the case page.
    expect(screen.getByText('Ho khan kéo dài 5 ngày')).toBeInTheDocument();
    expect(
      screen.queryByText('Không tìm thấy ca hoặc bạn không có quyền truy cập.'),
    ).not.toBeInTheDocument();
  });

  it('formats all Feature 007 extraction error codes in Vietnamese and guards invalid citation rect', async () => {
    const codes = [
      'EXTRACTION_NOT_ALLOWED',
      'EXTRACTION_BUSY',
      'EXTRACTION_STALE',
      'UNSUPPORTED_DOCUMENT',
      'EXTRACTION_TIMEOUT',
      'EXTRACTION_CONFIG',
      'EXTRACTION_QUOTA',
      'UNVERIFIED_SOURCE',
    ];
    for (const code of codes) {
      const msg = formatMedicalRecordError(
        new ApiClientError({
          message: 'raw internal error',
          kind: 'http',
          category: 'validation',
          status: 400,
          code,
        }),
      );
      expect(msg).not.toContain('raw internal error');
      expect(msg.length).toBeGreaterThan(10);
    }

    const badRectExtraction = {
      ...FIXTURE_EXTRACTION_SUCCESS,
      groups: {
        ...FIXTURE_EXTRACTION_SUCCESS.groups,
        symptoms: [
          {
            value: 'Ho khan 5 ngày',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 1,
              rect: { left: 0.8, top: 0.2, right: 0.3, bottom: 0.4 },
              source_text: 'Ho khan 5 ngày',
            },
          },
        ],
      },
    };
    const fetchFn = createAuthFetch((url) => {
      if (
        url ===
        `/api/medical-record/cases/${FIXTURE_CASE_ID}/documents/${FIXTURE_DOC_ID}/extraction`
      ) {
        return jsonResponse(badRectExtraction);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    const btns = await screen.findAllByRole('button', { name: 'Trang 1 — Xem nguồn' });
    fireEvent.click(btns[0]);
    expect(screen.queryByTestId('pdf-citation-highlight')).not.toBeInTheDocument();
  });

  it('prevents duplicate POST extraction clicks and isolates late response when switching cases mid-extraction', async () => {
    const caseBId = '88888888-8888-4888-8888-888888888888';
    const docBId = '99999999-9999-4999-8999-999999999990';

    let resolveCaseAPost!: (res: Response) => void;
    const caseAPostDeferred = new Promise<Response>((resolve) => {
      resolveCaseAPost = resolve;
    });
    let caseAPostCount = 0;

    const fetchFn = createAuthFetch((url, init) => {
      if (
        url ===
        `/api/medical-record/cases/${FIXTURE_CASE_ID}/documents/${FIXTURE_DOC_ID}/extraction`
      ) {
        if (init?.method === 'POST') {
          caseAPostCount += 1;
          return caseAPostDeferred;
        }
        return jsonResponse(FIXTURE_EXTRACTION_NOT_STARTED);
      }
      if (url === `/api/medical-record/cases/${caseBId}`) {
        return jsonResponse({
          id: caseBId,
          created_at: '2026-12-05T11:00:00Z',
          can_manage_access: false,
          document: {
            id: docBId,
            case_id: caseBId,
            original_filename: 'case_b.pdf',
            size_bytes: 512,
            page_count: 1,
            uploaded_at: '2026-12-05T11:01:00Z',
          },
        });
      }
      if (url === `/api/medical-record/cases/${caseBId}/documents/${docBId}/content`) {
        return new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46, 0x01]), {
          status: 200,
          headers: { 'Content-Type': 'application/pdf', 'Cache-Control': 'no-store' },
        });
      }
      if (url === `/api/medical-record/cases/${caseBId}/documents/${docBId}/extraction`) {
        return jsonResponse({
          ...FIXTURE_EXTRACTION_NO_FIXTURE,
          document_id: docBId,
        });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Link to={`/medical-record/cases/${caseBId}`}>Chuyển sang ca B</Link>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    // Wait for auto-triggered extraction loading state on Case A (1 POST only).
    expect(await screen.findByText(/Đang xử lý trích xuất/)).toBeInTheDocument();
    expect(caseAPostCount).toBe(1);

    // Switch directly to Case B while Case A extraction is still pending.
    fireEvent.click(screen.getByRole('link', { name: 'Chuyển sang ca B' }));
    expect(await screen.findByText('Không có dữ liệu Mock AI cho hồ sơ này')).toBeInTheDocument();

    // Resolve Case A late — must NOT overwrite Case B!
    resolveCaseAPost(jsonResponse(FIXTURE_EXTRACTION_SUCCESS));
    await waitFor(() => {
      expect(screen.getByText('Không có dữ liệu Mock AI cho hồ sơ này')).toBeInTheDocument();
    });
    expect(screen.queryByText('Ho khan kéo dài 5 ngày')).not.toBeInTheDocument();
  });

  it.each([
    [2, 2],
    [20, 10],
    [20, 20],
  ])('navigates a %i-page document from native page 1 to OCR page %i', async (count, target) => {
    const multiRegionExtraction = {
      document_id: FIXTURE_DOC_ID,
      source: 'gemini',
      status: 'succeeded',
      provenance: {
        provider: 'gemini',
        pipeline_key: 'mt1-v3',
        model: 'gemini-3.5-flash-lite',
        prompt_version: 'extraction_v4',
      },
      groups: {
        symptoms: [
          {
            value: 'Ho khan 5 ngày, sốt nhẹ',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 1,
              rect: { left: 0.1, top: 0.2, right: 0.4, bottom: 0.24 },
              source_text: 'Ho khan 5 ngày',
              source_type: 'native',
            },
            additional_citations: [
              {
                document_id: FIXTURE_DOC_ID,
                page: target,
                rect: { left: 0.15, top: 0.3, right: 0.45, bottom: 0.34 },
                source_text: 'Sốt nhẹ 38.0 C',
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
    };

    const fetchFn = createAuthFetch((url) => {
      if (url.endsWith('/extraction')) {
        return jsonResponse(multiRegionExtraction);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    }, count);

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    const toggleBtn = await screen.findByRole('button', { name: 'Xem nguồn (2)' });
    fireEvent.click(toggleBtn);
    const source1Btn = await screen.findByRole('button', { name: 'Nguồn 1 · Trang 1' });
    const source2Btn = await screen.findByRole('button', {
      name: `Nguồn 2 · Trang ${target} (OCR)`,
    });

    fireEvent.click(source1Btn);
    await waitFor(() => {
      expect(screen.getByText(`Trang 1 / ${count}`)).toBeInTheDocument();
    });
    const nativeHighlight = await screen.findByTestId('pdf-citation-highlight');
    expect(nativeHighlight).toHaveAttribute('data-source-type', 'native');
    expect(Number.parseFloat(nativeHighlight.style.left)).toBeCloseTo(0.1 * 600 * 1.1, 1);

    fireEvent.click(source2Btn);
    await waitFor(() => {
      expect(screen.getByText(`Trang ${target} / ${count}`)).toBeInTheDocument();
    });
    const ocrHighlight = await screen.findByTestId('pdf-citation-highlight');
    expect(ocrHighlight).toHaveAttribute('data-source-type', 'ocr');
    expect(Number.parseFloat(ocrHighlight.style.left)).toBeCloseTo(0.15 * 600 * 1.1, 1);
    expect(screen.getByTestId('pdf-citation-source-banner')).toHaveTextContent(/Nguồn OCR/);
  });

  it('renders UNSUPPORTED_DOCUMENT clearly without confusing with not_mentioned', async () => {
    const fetchFn = createAuthFetch((url) => {
      if (url.endsWith('/extraction')) {
        return jsonResponse({
          document_id: FIXTURE_DOC_ID,
          source: 'gemini',
          status: 'failed',
          error: { code: 'UNSUPPORTED_DOCUMENT', retryable: false },
        });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(
      await screen.findByText(/Tài liệu chưa được hỗ trợ hoặc không đọc được/),
    ).toBeInTheDocument();
    expect(screen.queryByText('Chưa có dữ liệu')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Thử xử lý lại' })).not.toBeInTheDocument();
  });

  it('renders group-level partial results with unverified/not_mentioned when failed without prior success', async () => {
    const failedWithPartial = {
      document_id: FIXTURE_DOC_ID,
      source: 'gemini',
      status: 'failed',
      error: { code: 'UNVERIFIED_SOURCE', retryable: false },
      last_attempt: {
        source: 'gemini',
        status: 'failed',
        error_code: 'UNVERIFIED_SOURCE',
        pipeline_key: 'mt1-v3',
        model: 'gemini-3.5-flash-lite',
        prompt_version: 'extraction_v4',
        attempted_at: '2026-12-18T08:00:00Z',
        partial: {
          groups: {
            symptoms: [
              {
                value: 'Sốt 38.5 C',
                citation: {
                  document_id: FIXTURE_DOC_ID,
                  page: 1,
                  rect: { left: 0.1, top: 0.1, right: 0.3, bottom: 0.14 },
                  source_text: 'Sốt 38.5 C',
                  source_type: 'native',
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
            medical_history: 'not_mentioned',
            medications: 'unverified',
            allergies: 'not_mentioned',
            test_times: 'unverified',
          },
        },
      },
    };

    const fetchFn = createAuthFetch((url) => {
      if (url.endsWith('/extraction')) {
        return jsonResponse(failedWithPartial);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Kết quả phân tích chưa hoàn chỉnh/)).toBeInTheDocument();
    expect(screen.queryByText(/Không công bố kết quả này/)).not.toBeInTheDocument();
    const partialSection = await screen.findByTestId('partial-extraction-section');
    expect(partialSection).toHaveTextContent('Sốt 38.5 C');
    expect(screen.getAllByText('Chưa xác định được').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText('Chưa có dữ liệu').length).toBeGreaterThanOrEqual(2);
  });

  it('preserves prior succeeded extraction separately from newer failed partial attempt', async () => {
    const succeededWithPartialAttempt = {
      ...FIXTURE_EXTRACTION_SUCCESS,
      source: 'gemini',
      last_attempt: {
        source: 'gemini',
        status: 'failed',
        error_code: 'EXTRACTION_UNAVAILABLE',
        pipeline_key: 'mt1-v3',
        model: 'gemini-3.5-flash-lite',
        prompt_version: 'extraction_v4',
        attempted_at: '2026-12-18T08:05:00Z',
        partial: {
          groups: {
            symptoms: [
              {
                value: 'Dữ kiện partial mới',
                citation: {
                  document_id: FIXTURE_DOC_ID,
                  page: 1,
                  rect: { left: 0.2, top: 0.2, right: 0.4, bottom: 0.24 },
                  source_text: 'Dữ kiện partial mới',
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
    };

    const fetchFn = createAuthFetch((url) => {
      if (url.endsWith('/extraction')) {
        return jsonResponse(succeededWithPartialAttempt);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText('Kết quả thành công trước đó đang sử dụng')).toBeInTheDocument();
    expect(screen.getByText('Ho khan kéo dài 5 ngày')).toBeInTheDocument();

    const partialSection = await screen.findByTestId('partial-extraction-section');
    expect(partialSection).toHaveTextContent('Dữ kiện partial mới');
    expect(partialSection).toHaveTextContent('Chưa xác định được');
  });
});

describe('Feature 007 FR17 v5.1 Regression Suite (T044)', () => {
  beforeEach(() => {
    destroySpy.mockClear();
    cleanupSpy.mockClear();
    cancelSpy.mockClear();
    HTMLCanvasElement.prototype.getContext = vi.fn(() => ({
      setTransform: vi.fn(),
    })) as unknown as typeof HTMLCanvasElement.prototype.getContext;
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders full v5.1 metadata across all 5 groups without double negation or value duplication', async () => {
    const v51Result = {
      document_id: FIXTURE_DOC_ID,
      source: 'gemini',
      status: 'succeeded',
      provenance: {
        provider: 'gemini',
        pipeline_key: 'mt1-v5.1',
        model: 'gemini-3.5-flash-lite',
        prompt_version: 'extraction_v5_1',
      },
      groups: {
        symptoms: [
          {
            value: 'Ho khan kéo dài 5 ngày (từng cơn) (Bệnh nhân, 5 ngày nay)',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 1,
              rect: { left: 0.1, top: 0.12, right: 0.45, bottom: 0.15 },
              source_text: 'Ho khan keo dai 5 ngay',
            },
            metadata: {
              assertion: 'present',
              subject: 'Bệnh nhân',
              time: '5 ngày nay',
              warning_codes: [],
            },
          },
          {
            value: 'Không sốt',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 1,
              rect: { left: 0.1, top: 0.16, right: 0.3, bottom: 0.19 },
              source_text: 'Khong sot',
            },
            metadata: {
              assertion: 'negated',
              warning_codes: [],
            },
          },
          {
            value: 'Nghi ngờ khó thở khi gắng sức',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 1,
              rect: { left: 0.1, top: 0.2, right: 0.5, bottom: 0.23 },
              source_text: 'Nghi ngo kho tho khi gang suc',
            },
            metadata: {
              assertion: 'uncertain',
              warning_codes: ['CHECK_CONFLICT'],
            },
          },
        ],
        medical_history: [
          {
            value: 'Tăng huyết áp',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 1,
              rect: { left: 0.1, top: 0.25, right: 0.4, bottom: 0.28 },
              source_text: 'Me bi tang huyet ap',
            },
            metadata: {
              assertion: 'present',
              subject: 'Mẹ',
              warning_codes: [],
            },
          },
        ],
        medications: [
          {
            value: 'Natri clorid 0,9%-500ml',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 2,
              rect: { left: 0.1, top: 0.1, right: 0.5, bottom: 0.13 },
              source_text: 'Dieu tri cu the',
            },
            additional_citations: [
              {
                document_id: FIXTURE_DOC_ID,
                page: 2,
                rect: { left: 0.1, top: 0.15, right: 0.7, bottom: 0.18 },
                source_text: 'Natri clorid 0,9%-500ml, 1 chai/lan, 1 lan/ngay, truyen tinh mach',
              },
            ],
            metadata: {
              assertion: 'present',
              status: 'ordered',
              formulation: '0,9%-500ml',
              dose: '1 chai/lần',
              frequency: '1 lần/ngày',
              route: 'truyền tĩnh mạch',
              warning_codes: ['CHECK_ORDER_SOURCE'],
            },
          },
        ],
        allergies: [
          {
            value: 'Penicillin (người bệnh, liều đầu tiên, Nổi mề đay, Tháng 4/2018)',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 1,
              rect: { left: 0.1, top: 0.3, right: 0.35, bottom: 0.33 },
              source_text: 'Di ung Penicillin gay noi me day',
            },
            metadata: {
              assertion: 'present',
              subject: 'người bệnh',
              dose: 'liều đầu tiên',
              reaction: 'Nổi mề đay',
              time: 'Tháng 4/2018',
              warning_codes: [],
            },
          },
        ],
        test_times: [
          {
            value: '08:30 ngày 01/12/2026',
            citation: {
              document_id: FIXTURE_DOC_ID,
              page: 2,
              rect: { left: 0.1, top: 0.4, right: 0.5, bottom: 0.43 },
              source_text: 'Lay mau cong thuc mau luc 08:30 ngay 01/12/2026',
            },
            metadata: {
              assertion: 'present',
              test_name: 'Công thức máu',
              event: 'collection',
              time: '08:30 ngày 01/12/2026',
              warning_codes: [],
            },
          },
        ],
      },
    };

    const labs = v51Result.groups.test_times;
    const sample = labs[0];
    labs.push({
      ...sample,
      value: '08:00',
      metadata: { ...sample.metadata, event: 'order', time: '08:00' },
    });
    for (const time of ['09:00', '10:00']) {
      labs.push({
        ...sample,
        value: time,
        metadata: { ...sample.metadata, test_name: 'Hóa sinh máu', time },
      });
    }
    const fetchFn = createAuthFetch((url) => {
      if (url.endsWith('/extraction')) {
        return jsonResponse(v51Result);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    expect(await screen.findByText('Ho khan kéo dài 5 ngày (từng cơn)')).toBeInTheDocument();
    expect(screen.queryByText(/^Gemini AI/)).not.toBeInTheDocument();
    expect(screen.getByText('Chủ thể: Bệnh nhân')).toBeInTheDocument();
    expect(screen.getByText('Thời gian: 5 ngày nay')).toBeInTheDocument();
    // Negated symptom kept intact without double negation.
    expect(screen.getByText('Không sốt')).toBeInTheDocument();
    expect(screen.queryByText(/Không Không sốt/)).not.toBeInTheDocument();
    expect(screen.getByText('Phủ định')).toBeInTheDocument();
    expect(screen.getByText('Chưa chắc chắn')).toBeInTheDocument();

    // Family history keeps subject distinct from patient.
    expect(screen.getByText('Tiền sử gia đình · Mẹ')).toBeInTheDocument();

    // Medication structured fields + route + Vietnamese warning.
    expect(screen.getByText('Đã có y lệnh')).toBeInTheDocument();
    expect(screen.getByText('0,9%-500ml')).toBeInTheDocument();
    expect(screen.getByText('1 chai/lần')).toBeInTheDocument();
    expect(screen.getByText('1 lần/ngày')).toBeInTheDocument();
    expect(screen.getByText('truyền tĩnh mạch')).toBeInTheDocument();
    expect(screen.getByText(/Cần kiểm tra nguồn y lệnh/)).toBeInTheDocument();

    // Allergy reaction & test time event.
    expect(screen.getByText('Penicillin')).toBeInTheDocument();
    expect(screen.getByText('Liều: liều đầu tiên')).toBeInTheDocument();
    expect(screen.getByText('Phản ứng: Nổi mề đay')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Thuốc' })).toBeInTheDocument();
    const lab = screen.getByRole('table', { name: 'Thời điểm xét nghiệm' });
    expect(within(lab).getByRole('rowheader', { name: 'Công thức máu' })).toBeInTheDocument();
    expect(within(lab).getByRole('columnheader', { name: 'Lấy mẫu' })).toBeInTheDocument();
    expect(
      within(lab).getByRole('button', { name: '08:30 ngày 01/12/2026' }).closest('td')?.cellIndex,
    ).toBe(2);

    expect(within(lab).getAllByRole('rowheader', { name: 'Hóa sinh máu' })).toHaveLength(2);
    expect(within(lab).getByRole('button', { name: '08:00' }).closest('tr')).toBe(
      within(lab).getByRole('button', { name: '08:30 ngày 01/12/2026' }).closest('tr'),
    );
    const order = within(lab).getByRole('button', { name: '08:00' });
    fireEvent.click(order);
    expect(order).toHaveAttribute('aria-pressed', 'true');
    expect(within(lab).getByRole('button', { name: '08:30 ngày 01/12/2026' })).toHaveAttribute(
      'aria-pressed',
      'false',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Natri clorid 0,9%-500ml' }));
    expect(order).toHaveAttribute('aria-pressed', 'false');
    await waitFor(() => {
      expect(screen.getByText('Trang 2 / 2')).toBeInTheDocument();
    });
    const hl1 = await screen.findByTestId('pdf-citation-highlight');
    // Focus the medication row, keeping the heading as secondary evidence.
    expect(Number.parseFloat(hl1.style.top)).toBeCloseTo(0.15 * 800 * 1.1, 1);

    const hl2 = await screen.findByTestId('pdf-citation-related');
    expect(Number.parseFloat(hl2.style.top)).toBeCloseTo(0.1 * 800 * 1.1, 1);
  });

  it('renders all 6 medication statuses with exact Vietnamese labels', async () => {
    const statuses = [
      ['home_current', 'Đang dùng'],
      ['ordered', 'Đã có y lệnh'],
      ['administered', 'Đã thực hiện'],
      ['stopped', 'Đã ngừng'],
      ['planned', 'Dự kiến sử dụng'],
      ['unknown', 'Chưa rõ trạng thái'],
    ] as const;

    const formulations = ['viên', 'Viên nén', 'ống', 'viên nang', '5 mg', 'viên'];
    const doses = ['1 viên', '1 viên nén', '1 ống/lần', '1 viên', '0,5 mg', '2 VIÊN'];
    const medExtraction = {
      document_id: FIXTURE_DOC_ID,
      source: 'gemini',
      status: 'succeeded',
      groups: {
        symptoms: [],
        medical_history: [],
        medications: statuses.map(([status], i) => ({
          value: `Thuốc ${i + 1}`,
          citation: {
            document_id: FIXTURE_DOC_ID,
            page: 1,
            rect: { left: 0.1, top: 0.1 + i * 0.05, right: 0.5, bottom: 0.13 + i * 0.05 },
            source_text: `Thuoc ${i + 1}`,
          },
          additional_citations:
            i === 0
              ? [
                  {
                    document_id: FIXTURE_DOC_ID,
                    page: 2,
                    source_type: 'ocr',
                    rect: { left: 0.1, top: 0.8, right: 0.5, bottom: 0.85 },
                    source_text: 'Thuốc 1 uống 1 viên',
                  },
                ]
              : [],
          metadata: {
            assertion: 'present',
            status,
            formulation: formulations[i],
            dose: doses[i],
            warning_codes: [],
          },
        })),
        allergies: [],
        test_times: [],
      },
    };

    const fetchFn = createAuthFetch((url) => {
      if (url.endsWith('/extraction')) {
        return jsonResponse(medExtraction);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    for (const [, label] of statuses) {
      expect(await screen.findByText(label)).toBeInTheDocument();
    }
    for (const [i, dose] of doses.entries()) {
      const row = screen.getByRole('button', { name: `Thuốc ${i + 1}` }).closest('tr')!;
      expect(within(row).getByText(dose)).toBeInTheDocument();
      const header = within(row).getByRole('rowheader');
      if (i === 3 || i === 4) {
        expect(header).toHaveTextContent(formulations[i]);
      } else {
        expect(within(header).queryByText(formulations[i])).not.toBeInTheDocument();
      }
    }
    const first = screen.getByRole('button', { name: 'Thuốc 1' });
    fireEvent.click(first);
    expect(await screen.findByText('Trang 2 / 2')).toBeInTheDocument();
    expect(await screen.findByTestId('pdf-citation-highlight')).toHaveAttribute(
      'data-source-type',
      'ocr',
    );
    fireEvent.click(within(first.closest('tr')!).getByRole('button', { name: 'Trang 1' }));
    expect(await screen.findByText('Trang 1 / 2')).toBeInTheDocument();
  });

  it.each([200, 500])(
    'renders partial data and page navigation after POST %i',
    async (httpStatus) => {
      const partialResponse = {
        document_id: FIXTURE_DOC_ID,
        source: 'gemini',
        status: httpStatus === 200 ? 'partial' : 'failed',
        error: { code: 'INVALID_EXTRACTION', retryable: true },
        last_attempt: {
          source: 'gemini',
          status: 'failed',
          error_code: 'INVALID_EXTRACTION',
          pipeline_key: 'a'.repeat(64),
          model: 'synthetic-fixture',
          prompt_version: 'extraction_v5_1',
          attempted_at: '2026-12-23T00:00:00Z',
          partial: {
            groups: {
              symptoms: [
                {
                  value: 'Ho khan kéo dài 5 ngày',
                  citation: {
                    page: 1,
                    rect: { left: 0.0967, top: 0.1325, right: 0.6, bottom: 0.155 },
                    source_text: 'Trieu chung: Ho khan keo dai 5 ngay',
                    document_id: FIXTURE_DOC_ID,
                  },
                  metadata: { assertion: 'present', warning_codes: [] },
                },
              ],
              medical_history: [],
              medications: [],
              allergies: [],
              test_times: [],
            },
            group_status: {
              symptoms: 'partial',
              medical_history: 'not_mentioned',
              medications: 'unverified',
              allergies: 'unverified',
              test_times: 'not_mentioned',
            },
            page_issues: [
              { page: 2, quality: 'degraded', reason: 'MIXED' },
              { page: 2, quality: 'unreadable', reason: 'OCR_FAILED' },
            ],
            missing_pages: true,
          },
        },
      };

      let postCount = 0;
      const fetchFn = createAuthFetch((url, init) => {
        if (url.endsWith('/extraction')) {
          if (init?.method === 'POST') {
            postCount += 1;
            if (httpStatus === 200) return jsonResponse(partialResponse);
            return jsonResponse({ code: 'INVALID_EXTRACTION', message: 'Partial' }, 500);
          }
          return jsonResponse(postCount === 0 ? FIXTURE_EXTRACTION_NOT_STARTED : partialResponse);
        }
        return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
      });

      render(
        <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
          <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
            <Routes>
              <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>,
      );

      expect(await screen.findByText(/Kết quả phân tích chưa hoàn chỉnh\./)).toBeInTheDocument();
      expect(
        screen.getByText(/Một số thông tin chưa xác minh được\. Vui lòng đối chiếu hồ sơ gốc\./),
      ).toBeInTheDocument();
      expect(screen.queryByText(/Không công bố kết quả này/)).not.toBeInTheDocument();

      const partialSection = await screen.findByTestId('partial-extraction-section');
      expect(partialSection).toHaveTextContent('Ho khan kéo dài 5 ngày');
      expect(partialSection).toHaveTextContent('Kết quả một phần');
      expect(screen.getByText('Hồ sơ có dấu hiệu thiếu trang.')).toBeInTheDocument();
      expect(screen.getByText(/Trang 2 có chất lượng đọc thấp/)).toBeInTheDocument();
      expect(screen.getByText(/Trang 2 không đọc được/)).toBeInTheDocument();

      const jumpButtons = screen.getAllByRole('button', { name: 'Xem trang 2' });
      fireEvent.click(jumpButtons[0]);
      await waitFor(() => {
        expect(screen.getByText('Trang 2 / 2')).toBeInTheDocument();
      });
    },
  );

  it.each([1, 2, 5, 10, 20])(
    'supports %i-page PDF and click-to-citation on the last page',
    async (pageCount) => {
      const lastPageExtraction = {
        document_id: FIXTURE_DOC_ID,
        source: 'gemini',
        status: 'succeeded',
        groups: {
          symptoms: [
            {
              value: `Triệu chứng trang ${pageCount}`,
              citation: {
                document_id: FIXTURE_DOC_ID,
                page: pageCount,
                rect: { left: 0.12, top: 0.22, right: 0.48, bottom: 0.26 },
                source_text: `Trieu chung trang ${pageCount}`,
              },
            },
          ],
          medical_history: [],
          medications: [],
          allergies: [],
          test_times: [],
        },
      };

      const fetchFn = createAuthFetch((url) => {
        if (url.endsWith('/extraction')) {
          return jsonResponse(lastPageExtraction);
        }
        return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
      }, pageCount);

      render(
        <MemoryRouter initialEntries={[`/medical-record/cases/${FIXTURE_CASE_ID}`]}>
          <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
            <Routes>
              <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>,
      );

      const citBtn = await screen.findByRole('button', {
        name: `Trang ${pageCount} — Xem nguồn`,
      });
      fireEvent.click(citBtn);
      await waitFor(() => {
        expect(screen.getByText(`Trang ${pageCount} / ${pageCount}`)).toBeInTheDocument();
      });
      const highlight = await screen.findByTestId('pdf-citation-highlight');
      expect(highlight).toBeInTheDocument();
      // Selecting a source keeps the full page in place.
      const stage = highlight.closest('.tm-pdf-stage') as HTMLElement;
      const center = vi.fn();
      highlight.scrollIntoView = center;
      expect(stage.scrollTop).toBe(0);
      fireEvent.click(citBtn);
      await waitFor(() =>
        expect(center).toHaveBeenCalledWith({ block: 'center', inline: 'nearest' }),
      );
      expect(stage.scrollTop).toBe(0);
    },
  );
});
