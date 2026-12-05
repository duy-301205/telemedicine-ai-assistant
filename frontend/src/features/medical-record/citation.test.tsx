import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { TokenResponse, User } from '../authentication/apiClient';
import { CaseDetailPage } from './CaseDetailPage';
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
      const totalPages = isOnePage ? 1 : 2;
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
      return jsonResponse({ ...FIXTURE_CASE_DETAIL_WITH_DOC, can_manage_access: false });
    }
    if (
      url === `/api/medical-record/cases/${FIXTURE_CASE_ID}/documents/${FIXTURE_DOC_ID}/content`
    ) {
      return new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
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
    expect(await screen.findByText(`Ca bệnh ${caseBId}`)).toBeInTheDocument();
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
      expect(screen.getByText(`Ca bệnh ${caseBId}`)).toBeInTheDocument();
    });
    expect(screen.getByText('Chưa có PDF')).toBeInTheDocument();
    expect(screen.queryByText('Đã có hồ sơ PDF')).not.toBeInTheDocument();
    expect(screen.queryByText(/case_a\.pdf/)).not.toBeInTheDocument();
    expect(screen.queryByTestId('pdf-citation-highlight')).not.toBeInTheDocument();
    expect(screen.queryByText('Mock AI')).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});
