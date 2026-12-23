import { StrictMode } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { TokenResponse, User } from '../authentication/apiClient';
import { CaseDetailPage } from '../medical-record/CaseDetailPage';
import type { History, ReportDetail, ReportSummary, Workspace } from './api';
import { ReportWorkspace } from './ReportWorkspace';

const DOCTOR_USER: User = {
  id: '11111111-1111-4111-8111-111111111111',
  email: 'doctor@example.com',
  display_name: 'BS. Report',
  role: 'DOCTOR',
  status: 'ACTIVE',
  must_change_password: false,
};

const STAFF_USER: User = {
  ...DOCTOR_USER,
  id: '22222222-2222-4222-8222-222222222222',
  email: 'staff@example.com',
  display_name: 'NV. Report',
  role: 'STAFF',
};

const TOKEN: TokenResponse = {
  session_id: 'sess-rep',
  access_token: 'synthetic-jwt',
  token_type: 'Bearer',
  expires_in: 900,
  must_change_password: false,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function makeSummary(
  id: string,
  version: number,
  isCurrent: boolean,
  stale = false,
): ReportSummary {
  return {
    id,
    version,
    createdAt: '2026-12-07T08:00:00Z',
    status: 'preliminary_mock',
    isCurrent,
    stale,
    generatorChanged: false,
    generator: { id: 'mock', version: '1' },
  };
}

function makeDetail(
  caseId: string,
  id: string,
  version: number,
  options: {
    isCurrent?: boolean;
    stale?: boolean;
    availability?: 'available' | 'unavailable';
  } = {},
): ReportDetail {
  const avail = options.availability ?? 'available';
  return {
    isCurrent: options.isCurrent ?? true,
    stale: options.stale ?? false,
    generatorChanged: false,
    report: {
      id,
      caseId,
      version,
      schemaVersion: 1,
      createdAt: '2026-12-07T08:00:00Z',
      status: 'preliminary_mock',
      generator: { id: 'mock', version: '1' },
      warning: 'Báo cáo sơ bộ Mock AI — không phải chẩn đoán xác định.',
      provenance: [
        {
          kind: 'medical_record',
          state: 'valid',
          resourceId: 'doc-1',
          attemptId: null,
          resultUpdatedAt: '2026-12-07T07:55:00Z',
          providerId: 'mock',
          providerVersion: null,
        },
        {
          kind: 'xray',
          state: 'valid',
          resourceId: 'img-1',
          attemptId: 'att-1',
          resultUpdatedAt: '2026-12-07T07:56:00Z',
          providerId: 'mock',
          providerVersion: '1',
        },
      ],
      statements: [
        {
          id: 'stmt-med-1',
          group: 'symptoms',
          text: `Triệu chứng: Triệu chứng v${version}: Ho khan 5 ngày`,
          evidenceIds: ['ev-med-1'],
        },
        {
          id: 'stmt-xray-1',
          group: 'xray',
          text: 'Mock AI X-quang — Cardiomegaly: điểm dự đoán 0.75',
          evidenceIds: ['ev-xray-1'],
        },
      ],
      gaps: [{ group: 'allergies', reason: 'not_in_source' }],
      checklist: [
        {
          id: 'chk-1',
          text: 'Đối chiếu trực tiếp tài liệu gốc trước hội chẩn.',
          reason: 'unverified',
        },
      ],
      evidence: [
        {
          id: 'ev-med-1',
          kind: 'citation',
          availability: avail,
          citation: {
            documentId: 'doc-1',
            page: 1,
            sourceText: 'Ho khan 5 ngày',
            rect: { left: 0.1, top: 0.1, right: 0.4, bottom: 0.2 },
          },
          xray: null,
        },
        {
          id: 'ev-xray-1',
          kind: 'xray',
          availability: avail,
          citation: null,
          xray: {
            imageId: 'img-1',
            attemptId: 'att-1',
            label: 'Cardiomegaly',
            score: 0.75,
            rois: [{ id: 'roi-1', x: 0.2, y: 0.2, width: 0.3, height: 0.3 }],
          },
        },
      ],
    },
  };
}

function setupAuthFetch(
  user: User,
  handler: (url: string, init?: RequestInit) => Response | Promise<Response>,
) {
  const fetchFn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    if (url.endsWith('/api/auth/refresh')) {
      return jsonResponse(TOKEN);
    }
    if (url.endsWith('/api/auth/me')) {
      return jsonResponse(user);
    }
    return handler(url, init);
  });
  vi.stubGlobal('fetch', fetchFn);
  return fetchFn;
}

describe('ReportWorkspace', () => {
  beforeEach(() => {
    sessionStorage.setItem('telemedicine_ai.refresh_token', 'rt-report');
    vi.restoreAllMocks();
  });

  afterEach(() => {
    sessionStorage.clear();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders readiness, does not auto-generate on mount, and lets DOCTOR generate and export with blob cleanup', async () => {
    const caseId = 'case-a';
    const token = 'a'.repeat(64);
    const workspaceEmpty: Workspace = {
      readiness: {
        medicalRecord: 'valid',
        xray: 'missing',
        canGenerate: true,
        sourceToken: token,
        generator: { id: 'mock', version: '1' },
      },
      current: null,
    };
    const generated = makeDetail(caseId, 'rep-1', 1);
    const historyAfter: History = {
      items: [makeSummary('rep-1', 1, true)],
      nextBeforeVersion: null,
    };

    let postCount = 0;
    const fetchFn = setupAuthFetch(DOCTOR_USER, (url, init) => {
      if (url === `/api/medical-record/cases/${caseId}/reports` && init?.method === 'GET') {
        return jsonResponse(workspaceEmpty);
      }
      if (url.startsWith(`/api/medical-record/cases/${caseId}/reports/history`)) {
        return jsonResponse(postCount > 0 ? historyAfter : { items: [], nextBeforeVersion: null });
      }
      if (url === `/api/medical-record/cases/${caseId}/reports` && init?.method === 'POST') {
        postCount += 1;
        return jsonResponse(generated, 201);
      }
      if (url === `/api/medical-record/cases/${caseId}/reports/rep-1/export/pdf`) {
        return new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
          status: 200,
          headers: {
            'Content-Type': 'application/pdf',
            'Content-Disposition': 'attachment; filename="report-rep-1.pdf"',
          },
        });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    const createUrlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock-pdf');
    const revokeUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});

    render(
      <StrictMode>
        <AuthProvider fetchFn={fetchFn}>
          <ReportWorkspace caseId={caseId} />
        </AuthProvider>
      </StrictMode>,
    );

    await screen.findByText(/Chưa có báo cáo sơ bộ/i);
    expect(postCount).toBe(0);

    fireEvent.click(screen.getByTestId('report-generate-btn'));
    await screen.findByText('Triệu chứng v1: Ho khan 5 ngày');
    expect(screen.getByText('1. Triệu chứng')).toBeInTheDocument();
    const summary = screen.getByTestId('report-document-card');
    expect(summary).not.toHaveTextContent(
      /ev-med-|ev-xray-|Tham chiếu bằng chứng|Provenance nguồn/,
    );
    const sources = screen.getByText('Đối chiếu nguồn của phiên bản này');
    expect(sources.closest('details')).not.toHaveAttribute('open');
    fireEvent.click(sources);
    expect(screen.getByTestId('report-nav-ev-med-1')).toBeVisible();
    expect(postCount).toBe(1);

    fireEvent.click(screen.getByTestId('report-export-pdf-btn'));
    await waitFor(() => {
      expect(createUrlSpy).toHaveBeenCalledTimes(1);
      expect(revokeUrlSpy).toHaveBeenCalledWith('blob:mock-pdf');
    });
  });

  it('hides generate and export actions for STAFF and enforces unavailable evidence state', async () => {
    const caseId = 'case-staff';
    const detail = makeDetail(caseId, 'rep-1', 1, {
      stale: true,
      availability: 'unavailable',
    });
    const fetchFn = setupAuthFetch(STAFF_USER, (url) => {
      if (url === `/api/medical-record/cases/${caseId}/reports`) {
        return jsonResponse({
          readiness: {
            medicalRecord: 'valid',
            xray: 'valid',
            canGenerate: true,
            sourceToken: 'c'.repeat(64),
            generator: { id: 'mock', version: '1' },
          },
          current: makeSummary('rep-1', 1, true, true),
        } satisfies Workspace);
      }
      if (url.startsWith(`/api/medical-record/cases/${caseId}/reports/history`)) {
        return jsonResponse({
          items: [makeSummary('rep-1', 1, true, true)],
          nextBeforeVersion: null,
        });
      }
      if (url === `/api/medical-record/cases/${caseId}/reports/rep-1`) {
        return jsonResponse(detail);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    render(
      <AuthProvider fetchFn={fetchFn}>
        <ReportWorkspace caseId={caseId} />
      </AuthProvider>,
    );

    await screen.findByText(/Triệu chứng v1: Ho khan 5 ngày/);
    expect(screen.queryByTestId('report-generate-btn')).toBeNull();
    expect(screen.queryByTestId('report-export-pdf-btn')).toBeNull();
    expect(screen.queryByTestId('report-export-json-btn')).toBeNull();
    expect(screen.getByTestId('report-stale-warning')).toBeInTheDocument();
    expect(screen.getByTestId('report-nav-ev-med-1')).toBeDisabled();
    expect(screen.getByTestId('report-nav-ev-xray-1')).toBeDisabled();
  });

  it('reconciles workspace on 503 lost-response during generate instead of blindly retrying', async () => {
    const caseId = 'case-503';
    const token = 'd'.repeat(64);
    const committedDetail = makeDetail(caseId, 'rep-committed', 1);
    let workspaceCalls = 0;

    const fetchFn = setupAuthFetch(DOCTOR_USER, (url, init) => {
      if (url === `/api/medical-record/cases/${caseId}/reports` && init?.method === 'GET') {
        workspaceCalls += 1;
        if (workspaceCalls === 1) {
          return jsonResponse({
            readiness: {
              medicalRecord: 'valid',
              xray: 'missing',
              canGenerate: true,
              sourceToken: token,
              generator: { id: 'mock', version: '1' },
            },
            current: null,
          });
        }
        return jsonResponse({
          readiness: {
            medicalRecord: 'valid',
            xray: 'missing',
            canGenerate: true,
            sourceToken: token,
            generator: { id: 'mock', version: '1' },
          },
          current: makeSummary('rep-committed', 1, true),
        });
      }
      if (url.startsWith(`/api/medical-record/cases/${caseId}/reports/history`)) {
        return jsonResponse({
          items: workspaceCalls > 1 ? [makeSummary('rep-committed', 1, true)] : [],
          nextBeforeVersion: null,
        });
      }
      if (url === `/api/medical-record/cases/${caseId}/reports` && init?.method === 'POST') {
        return jsonResponse(
          { code: 'SERVICE_UNAVAILABLE', message: 'Service is unavailable.' },
          503,
        );
      }
      if (url === `/api/medical-record/cases/${caseId}/reports/rep-committed`) {
        return jsonResponse(committedDetail);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    render(
      <AuthProvider fetchFn={fetchFn}>
        <ReportWorkspace caseId={caseId} />
      </AuthProvider>,
    );

    await screen.findByTestId('report-generate-btn');
    fireEvent.click(screen.getByTestId('report-generate-btn'));

    await screen.findByText(/Triệu chứng v1: Ho khan 5 ngày/);
    expect(screen.getByText(/đã được đồng bộ lại từ máy chủ/i)).toBeInTheDocument();
  });

  it('isolates async responses across case A -> B -> A and version v1 -> v2 switching', async () => {
    const delayedCaseA = deferred<Response>();
    let caseAFetched = 0;

    const fetchFn = setupAuthFetch(DOCTOR_USER, (url) => {
      if (url === '/api/medical-record/cases/case-a/reports') {
        caseAFetched += 1;
        if (caseAFetched === 1) {
          return delayedCaseA.promise;
        }
        return jsonResponse({
          readiness: {
            medicalRecord: 'valid',
            xray: 'valid',
            canGenerate: true,
            sourceToken: 'e'.repeat(64),
            generator: { id: 'mock', version: '1' },
          },
          current: makeSummary('rep-a2', 2, true),
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-a/reports/history')) {
        return jsonResponse({
          items: [makeSummary('rep-a2', 2, true), makeSummary('rep-a1', 1, false)],
          nextBeforeVersion: null,
        });
      }
      if (url === '/api/medical-record/cases/case-a/reports/rep-a2') {
        return jsonResponse(makeDetail('case-a', 'rep-a2', 2, { isCurrent: true }));
      }
      if (url === '/api/medical-record/cases/case-a/reports/rep-a1') {
        return jsonResponse(makeDetail('case-a', 'rep-a1', 1, { isCurrent: false }));
      }
      if (url === '/api/medical-record/cases/case-b/reports') {
        return jsonResponse({
          readiness: {
            medicalRecord: 'missing',
            xray: 'missing',
            canGenerate: false,
            sourceToken: 'f'.repeat(64),
            generator: { id: 'mock', version: '1' },
          },
          current: null,
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-b/reports/history')) {
        return jsonResponse({ items: [], nextBeforeVersion: null });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    const { rerender } = render(
      <AuthProvider fetchFn={fetchFn}>
        <ReportWorkspace caseId="case-a" />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(caseAFetched).toBe(1);
    });

    // Switch immediately to case B before case A's first request resolves.
    rerender(
      <AuthProvider fetchFn={fetchFn}>
        <ReportWorkspace caseId="case-b" />
      </AuthProvider>,
    );

    await screen.findByText(/Chưa có báo cáo sơ bộ/i);

    // Resolve stale case A response late — must NOT overwrite case B!
    delayedCaseA.resolve(
      jsonResponse({
        readiness: {
          medicalRecord: 'valid',
          xray: 'valid',
          canGenerate: true,
          sourceToken: '0'.repeat(64),
          generator: { id: 'mock', version: '1' },
        },
        current: makeSummary('rep-stale-a', 99, true),
      }),
    );

    await waitFor(() => {
      expect(screen.queryByText(/v99/)).toBeNull();
    });

    // Switch back to case A and switch between v2 and v1.
    rerender(
      <AuthProvider fetchFn={fetchFn}>
        <ReportWorkspace caseId="case-a" />
      </AuthProvider>,
    );

    await screen.findByText(/Triệu chứng v2: Ho khan 5 ngày/);
    fireEvent.click(screen.getByTestId('report-history-item-rep-a1'));
    await screen.findByText(/Triệu chứng v1: Ho khan 5 ngày/);
    expect(screen.getByText(/Phiên bản lịch sử/i)).toBeInTheDocument();
  });

  it('isolates evidence navigation context and ignores stale navigation errors on version switch (F-005-01)', async () => {
    const navGate = deferred<string | null>();
    const onNavigateXray = vi.fn().mockImplementation(() => navGate.promise);

    const fetchFn = setupAuthFetch(DOCTOR_USER, async (url) => {
      if (url === '/api/medical-record/cases/case-nav/reports') {
        return jsonResponse({
          readiness: {
            medicalRecord: 'valid',
            xray: 'valid',
            canGenerate: true,
            sourceToken: 'a'.repeat(64),
            generator: { id: 'mock', version: '1' },
          },
          current: makeSummary('rep-2', 2, true),
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-nav/reports/history')) {
        return jsonResponse({
          items: [makeSummary('rep-2', 2, true), makeSummary('rep-1', 1, false)],
          nextBeforeVersion: null,
        });
      }
      if (url === '/api/medical-record/cases/case-nav/reports/rep-2') {
        return jsonResponse(makeDetail('case-nav', 'rep-2', 2, { isCurrent: true }));
      }
      if (url === '/api/medical-record/cases/case-nav/reports/rep-1') {
        return jsonResponse(makeDetail('case-nav', 'rep-1', 1, { isCurrent: false }));
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    render(
      <AuthProvider fetchFn={fetchFn}>
        <ReportWorkspace caseId="case-nav" onNavigateXray={onNavigateXray} />
      </AuthProvider>,
    );

    await screen.findByText(/Triệu chứng v2: Ho khan 5 ngày/);
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    expect(onNavigateXray).toHaveBeenCalledWith(expect.objectContaining({ id: 'ev-xray-1' }), {
      reportId: 'rep-2',
      version: 2,
    });

    // Switch to v1 while v2 navigation revalidation is still pending.
    fireEvent.click(screen.getByTestId('report-history-item-rep-1'));
    await screen.findByText(/Triệu chứng v1: Ho khan 5 ngày/);

    navGate.resolve('Bằng chứng X-quang của phiên bản báo cáo này không còn khả dụng.');
    await waitFor(() => {
      expect(screen.queryByText(/không còn khả dụng/i)).toBeNull();
    });
  });

  it('guards history pagination against reload and regenerate races (F-005-02)', async () => {
    const staleMoreGate = deferred<Response>();
    const staleErrorGate = deferred<Response>();
    let historyCalls = 0;

    const fetchFn = setupAuthFetch(DOCTOR_USER, async (url, init) => {
      const method = init?.method ?? 'GET';
      if (url === '/api/medical-record/cases/case-hist/reports' && method === 'GET') {
        return jsonResponse({
          readiness: {
            medicalRecord: 'valid',
            xray: 'valid',
            canGenerate: true,
            sourceToken: 'b'.repeat(64),
            generator: { id: 'mock', version: '1' },
          },
          current: makeSummary('rep-10', 10, true),
        });
      }
      if (url === '/api/medical-record/cases/case-hist/reports' && method === 'POST') {
        return jsonResponse(makeDetail('case-hist', 'rep-11', 11, { isCurrent: true }), 201);
      }
      if (url === '/api/medical-record/cases/case-hist/reports/history?limit=10') {
        historyCalls += 1;
        if (historyCalls === 1) {
          return jsonResponse({
            items: [makeSummary('rep-10', 10, true)],
            nextBeforeVersion: 10,
          });
        }
        if (historyCalls === 2) {
          return jsonResponse({
            items: [makeSummary('rep-10', 10, true), makeSummary('rep-9', 9, false)],
            nextBeforeVersion: 9,
          });
        }
        return jsonResponse({
          items: [makeSummary('rep-11', 11, true), makeSummary('rep-10', 10, false)],
          nextBeforeVersion: 10,
        });
      }
      if (url === '/api/medical-record/cases/case-hist/reports/history?beforeVersion=10&limit=10') {
        return staleMoreGate.promise;
      }
      if (url === '/api/medical-record/cases/case-hist/reports/history?beforeVersion=9&limit=10') {
        return staleErrorGate.promise;
      }
      if (url === '/api/medical-record/cases/case-hist/reports/rep-10') {
        return jsonResponse(makeDetail('case-hist', 'rep-10', 10, { isCurrent: true }));
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    render(
      <AuthProvider fetchFn={fetchFn}>
        <ReportWorkspace caseId="case-hist" />
      </AuthProvider>,
    );

    await screen.findByTestId('report-history-item-rep-10');
    // Start load-more (beforeVersion=10), then trigger reload before it resolves.
    fireEvent.click(screen.getByTestId('report-history-more-btn'));
    fireEvent.click(screen.getByTestId('report-refresh-btn'));

    await screen.findByTestId('report-history-item-rep-9');

    // Stale load-more resolves late with v1 — must NOT overwrite cursor or append stale items.
    staleMoreGate.resolve(
      jsonResponse({
        items: [makeSummary('rep-1', 1, false)],
        nextBeforeVersion: null,
      }),
    );

    await waitFor(() => {
      expect(screen.queryByTestId('report-history-item-rep-1')).toBeNull();
    });
    expect(screen.getByTestId('report-history-more-btn')).toBeEnabled();

    // Start load-more (beforeVersion=9), then trigger regenerate; stale error must be ignored.
    fireEvent.click(screen.getByTestId('report-history-more-btn'));
    fireEvent.click(screen.getByTestId('report-generate-btn'));
    await screen.findByTestId('report-history-item-rep-11');

    staleErrorGate.resolve(
      jsonResponse({ code: 'SERVICE_UNAVAILABLE', message: 'stale error' }, 503),
    );
    await waitFor(() => {
      expect(screen.queryByText(/stale error/i)).toBeNull();
    });
    expect(screen.getByTestId('report-history-more-btn')).toBeEnabled();
  });

  it('revalidates report evidence availability and analysis status before navigating from CaseDetailPage (F-005-01)', async () => {
    let reportDetailReads = 0;
    let revalidationMode: 'unavailable' | 'failed-analysis' | 'network-error' | 'revoked' =
      'unavailable';

    const fetchFn = setupAuthFetch(DOCTOR_USER, async (url) => {
      if (url === '/api/medical-record/cases/case-cd') {
        return jsonResponse({
          id: 'case-cd',
          created_by_user_id: DOCTOR_USER.id,
          responsible_doctor_id: DOCTOR_USER.id,
          created_at: '2026-12-07T07:00:00Z',
          can_manage_access: false,
          document: null,
          extraction: null,
        });
      }
      if (url === '/api/medical-record/cases/case-cd/reports') {
        return jsonResponse({
          readiness: {
            medicalRecord: 'missing',
            xray: 'valid',
            canGenerate: true,
            sourceToken: 'c'.repeat(64),
            generator: { id: 'mock', version: '1' },
          },
          current: makeSummary('rep-cd-1', 1, true),
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-cd/reports/history')) {
        return jsonResponse({
          items: [makeSummary('rep-cd-1', 1, true)],
          nextBeforeVersion: null,
        });
      }
      if (url === '/api/medical-record/cases/case-cd/reports/rep-cd-1') {
        reportDetailReads += 1;
        if (reportDetailReads === 1) {
          return jsonResponse(makeDetail('case-cd', 'rep-cd-1', 1, { availability: 'available' }));
        }
        if (revalidationMode === 'unavailable') {
          return jsonResponse(
            makeDetail('case-cd', 'rep-cd-1', 1, { availability: 'unavailable' }),
          );
        }
        if (revalidationMode === 'network-error') {
          throw new Error('network down');
        }
        if (revalidationMode === 'revoked') {
          return jsonResponse({ code: 'NOT_FOUND', message: 'Not found' }, 404);
        }
        return jsonResponse(makeDetail('case-cd', 'rep-cd-1', 1, { availability: 'available' }));
      }
      if (url === '/api/medical-record/cases/case-cd/xray') {
        return jsonResponse({
          image: {
            imageId: 'img-1',
            mediaType: 'image/png',
            sizeBytes: 128,
            width: 64,
            height: 64,
            paConfirmed: true,
            uploadedAt: '2026-12-07T07:50:00Z',
            uploadedBy: DOCTOR_USER.id,
            sourceOrientation: 1,
          },
        });
      }
      if (url === '/api/medical-record/cases/case-cd/xray/img-1/analysis') {
        return jsonResponse({
          imageId: 'img-1',
          status: 'failed',
          provider: { kind: 'mock', id: 'mock', version: '1' },
          processedAt: '2026-12-07T07:56:00Z',
          error: { code: 'PROCESSING_INTERRUPTED', retryable: true },
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-cd/doctor-reports/confirmed')) {
        return jsonResponse({ items: [], nextBeforeVersion: null });
      }
      if (url.startsWith('/api/medical-record/cases/case-cd/doctor-reports')) {
        return jsonResponse({
          selectedSource: null,
          currentConfirmed: null,
          ownDraft: null,
          canEdit: true,
        });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/medical-record/cases/case-cd']}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    fireEvent.click(await screen.findByRole('tab', { name: 'Báo cáo hội chẩn' }));
    await screen.findByTestId('report-nav-ev-xray-1');

    // 1. Server revalidation reports unavailable (e.g. attempt changed) -> stays on report tab.
    revalidationMode = 'unavailable';
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    await screen.findByText(/không còn khả dụng hoặc nguồn đã thay đổi/i);
    expect(screen.getByTestId('report-workspace')).toBeInTheDocument();

    // 2. X-ray analysis status is failed -> stays on report tab.
    revalidationMode = 'failed-analysis';
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    await screen.findByText(/chưa hoàn tất hợp lệ/i);
    expect(screen.getByTestId('report-workspace')).toBeInTheDocument();

    // 3. Revalidation network error -> stays on report tab with safe error.
    revalidationMode = 'network-error';
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    await screen.findByText(/Không thể xác minh ảnh X-quang hiện tại/i);

    // 4. Revoked access (404) -> clears clinical state.
    revalidationMode = 'revoked';
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    await screen.findByText(/Không tìm thấy ca hoặc bạn không có quyền truy cập/i);
  });

  it('cancels CaseDetailPage tab-switch side effects on v2 -> v1 switch, tab leave/return, consecutive clicks, and unmount (F-005-01)', async () => {
    let v2RevalidateGate = deferred<Response>();
    const v1LoadGate = deferred<Response>();
    let holdV2Revalidation = false;
    let holdV1Load = false;
    let v2RevalidateCalls = 0;

    const fetchFn = setupAuthFetch(DOCTOR_USER, async (url) => {
      if (url === '/api/medical-record/cases/case-cancel') {
        return jsonResponse({
          id: 'case-cancel',
          created_by_user_id: DOCTOR_USER.id,
          responsible_doctor_id: DOCTOR_USER.id,
          created_at: '2026-12-07T07:00:00Z',
          can_manage_access: false,
          document: null,
          extraction: null,
        });
      }
      if (url === '/api/medical-record/cases/case-cancel/reports') {
        return jsonResponse({
          readiness: {
            medicalRecord: 'missing',
            xray: 'valid',
            canGenerate: true,
            sourceToken: 'd'.repeat(64),
            generator: { id: 'mock', version: '1' },
          },
          current: makeSummary('rep-v2', 2, true),
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-cancel/reports/history')) {
        return jsonResponse({
          items: [makeSummary('rep-v2', 2, true), makeSummary('rep-v1', 1, false)],
          nextBeforeVersion: null,
        });
      }
      if (url === '/api/medical-record/cases/case-cancel/reports/rep-v2') {
        v2RevalidateCalls += 1;
        if (holdV2Revalidation && v2RevalidateCalls >= 2) {
          return v2RevalidateGate.promise;
        }
        return jsonResponse(makeDetail('case-cancel', 'rep-v2', 2, { isCurrent: true }));
      }
      if (url === '/api/medical-record/cases/case-cancel/reports/rep-v1') {
        if (holdV1Load) {
          return v1LoadGate.promise;
        }
        return jsonResponse(makeDetail('case-cancel', 'rep-v1', 1, { isCurrent: false }));
      }
      if (url === '/api/medical-record/cases/case-cancel/xray') {
        return jsonResponse({
          image: {
            imageId: 'img-1',
            mediaType: 'image/png',
            sizeBytes: 128,
            width: 64,
            height: 64,
            paConfirmed: true,
            uploadedAt: '2026-12-07T07:50:00Z',
            uploadedBy: DOCTOR_USER.id,
            sourceOrientation: 1,
          },
        });
      }
      if (url === '/api/medical-record/cases/case-cancel/xray/img-1/content') {
        return new Response(new Uint8Array([137, 80, 78, 71]), {
          status: 200,
          headers: { 'Content-Type': 'image/png' },
        });
      }
      if (url === '/api/medical-record/cases/case-cancel/xray/img-1/analysis') {
        return jsonResponse({
          imageId: 'img-1',
          status: 'succeeded',
          provider: { kind: 'mock', id: 'mock', version: '1' },
          processedAt: '2026-12-07T07:56:00Z',
          predictions: [
            {
              label: 'Cardiomegaly',
              score: 0.75,
              rois: [{ id: 'roi-1', x: 0.2, y: 0.2, width: 0.3, height: 0.3 }],
            },
            { label: 'Pleural Effusion', score: 0.1, rois: [] },
            { label: 'Lung Opacity', score: 0.15, rois: [] },
          ],
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-cancel/doctor-reports/confirmed')) {
        return jsonResponse({ items: [], nextBeforeVersion: null });
      }
      if (url.startsWith('/api/medical-record/cases/case-cancel/doctor-reports')) {
        return jsonResponse({
          selectedSource: null,
          currentConfirmed: null,
          ownDraft: null,
          canEdit: true,
        });
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={['/medical-record/cases/case-cancel']}>
        <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
          <Routes>
            <Route path="/medical-record/cases/:caseId" element={<CaseDetailPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );

    fireEvent.click(await screen.findByRole('tab', { name: 'Báo cáo hội chẩn' }));
    await screen.findByTestId('report-nav-ev-xray-1');

    // 1. Start v2 navigation, immediately click v1 (while v1 is still loading), then resolve v2 late.
    holdV2Revalidation = true;
    holdV1Load = true;
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    fireEvent.click(screen.getByTestId('report-history-item-rep-v1'));

    v2RevalidateGate.resolve(
      jsonResponse(makeDetail('case-cancel', 'rep-v2', 2, { isCurrent: true })),
    );
    v1LoadGate.resolve(jsonResponse(makeDetail('case-cancel', 'rep-v1', 1, { isCurrent: false })));

    await screen.findByText(/Triệu chứng v1: Ho khan 5 ngày/);
    expect(screen.getByRole('tab', { name: 'Báo cáo hội chẩn' })).toHaveAttribute(
      'aria-selected',
      'true',
    );

    // 2. Start navigation on v1, switch tab away and back, then resolve stale navigation.
    // Switch back to v2 first with normal response.
    holdV2Revalidation = false;
    fireEvent.click(screen.getByTestId('report-history-item-rep-v2'));
    await screen.findByText(/Triệu chứng v2: Ho khan 5 ngày/);

    v2RevalidateGate = deferred<Response>();
    holdV2Revalidation = true;
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    fireEvent.click(screen.getByRole('tab', { name: 'Hồ sơ bệnh án' }));
    holdV2Revalidation = false;
    fireEvent.click(screen.getByRole('tab', { name: 'Báo cáo hội chẩn' }));

    v2RevalidateGate.resolve(
      jsonResponse(makeDetail('case-cancel', 'rep-v2', 2, { isCurrent: true })),
    );
    await waitFor(() => {
      expect(screen.getByRole('tab', { name: 'Báo cáo hội chẩn' })).toHaveAttribute(
        'aria-selected',
        'true',
      );
    });
    await screen.findByTestId('report-nav-ev-xray-1');

    // 3. Consecutive navigation clicks: stale 404 from first click must not trigger access loss.
    const firstClickGate = deferred<Response>();
    const secondClickGate = deferred<Response>();
    let consecutiveStep = 0;
    v2RevalidateGate = firstClickGate;
    // Route first and second revalidation separately via promise resolution order.
    const origImpl = fetchFn.getMockImplementation()!;
    fetchFn.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/medical-record/cases/case-cancel/reports/rep-v2') {
        consecutiveStep += 1;
        if (consecutiveStep === 1) {
          return firstClickGate.promise;
        }
        return secondClickGate.promise;
      }
      return origImpl(input, init);
    });

    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    firstClickGate.resolve(jsonResponse({ code: 'NOT_FOUND', message: 'stale 404' }, 404));
    secondClickGate.resolve(
      jsonResponse(makeDetail('case-cancel', 'rep-v2', 2, { isCurrent: true })),
    );

    // 4. Valid second navigation switches to X-ray tab and mounts X-ray transform layer.
    await screen.findByTestId('xray-transform-layer');
    expect(screen.getByRole('tab', { name: 'Ảnh X-quang' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(screen.queryByText(/Không tìm thấy ca hoặc bạn không có quyền/i)).toBeNull();

    // 5. Unmount during pending navigation causes no error or late side effect.
    fetchFn.mockImplementation(origImpl);
    fireEvent.click(screen.getByRole('tab', { name: 'Báo cáo hội chẩn' }));
    await screen.findByTestId('report-nav-ev-xray-1');
    const unmountGate = deferred<Response>();
    fetchFn.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/medical-record/cases/case-cancel/reports/rep-v2') {
        return unmountGate.promise;
      }
      return origImpl(input, init);
    });
    fireEvent.click(screen.getByTestId('report-nav-ev-xray-1'));
    unmount();
    unmountGate.resolve(jsonResponse({ code: 'NOT_FOUND', message: 'unmounted' }, 404));
  });

  it('supports merged report flow: AI preliminary -> edit with unsaved warning -> confirm -> toggle views -> reload defaults to confirmed', async () => {
    let savedDraftRevision = 0;
    let confirmedOnce = false;
    const confirmedDetailPayload = {
      summary: {
        id: 'conf-1',
        version: 1,
        aiReportId: 'rep-merge-1',
        confirmedBy: DOCTOR_USER.id,
        confirmedAt: '2026-12-23T11:30:00Z',
        isCurrent: true,
        source: {
          aiReportId: 'rep-merge-1',
          stale: false,
          isCurrent: true,
          generatorChanged: false,
          canConfirm: true,
        },
      },
      draftId: 'draft-1',
      draftRevision: 1,
      content: {
        edits: [{ statementId: 'stmt-1', replacement: 'Ho khan 5 ngày, đã đối chiếu hồ sơ gốc.' }],
        notes: 'Đã kiểm tra lâm sàng.',
      },
      statements: [
        {
          statementId: 'stmt-1',
          text: 'Ho khan 5 ngày, đã đối chiếu hồ sơ gốc.',
          origin: 'DOCTOR_AUTHORED',
          evidenceIds: [],
        },
      ],
      schemaVersion: 1,
    };

    const fetchFn = setupAuthFetch(DOCTOR_USER, async (url, init) => {
      if (url === '/api/medical-record/cases/case-merge/reports') {
        return jsonResponse({
          readiness: {
            medicalRecord: 'valid',
            xray: 'valid',
            canGenerate: true,
            sourceToken: 'e'.repeat(64),
            generator: { id: 'mock', version: '1' },
          },
          current: makeSummary('rep-merge-1', 1, true),
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-merge/reports/history')) {
        return jsonResponse({
          items: [makeSummary('rep-merge-1', 1, true)],
          nextBeforeVersion: null,
        });
      }
      if (url === '/api/medical-record/cases/case-merge/reports/rep-merge-1') {
        return jsonResponse(makeDetail('case-merge', 'rep-merge-1', 1, { isCurrent: true }));
      }
      if (
        url.startsWith('/api/medical-record/cases/case-merge/doctor-reports?') ||
        url === '/api/medical-record/cases/case-merge/doctor-reports'
      ) {
        return jsonResponse({
          selectedSource: {
            aiReportId: 'rep-merge-1',
            stale: false,
            isCurrent: true,
            generatorChanged: false,
            canConfirm: true,
          },
          currentConfirmed: confirmedOnce ? confirmedDetailPayload.summary : null,
          ownDraft:
            savedDraftRevision > 0
              ? {
                  id: 'draft-1',
                  aiReportId: 'rep-merge-1',
                  ownerId: DOCTOR_USER.id,
                  revision: savedDraftRevision,
                  content: confirmedDetailPayload.content,
                  savedAt: '2026-12-23T11:25:00Z',
                }
              : null,
          canEdit: true,
        });
      }
      if (url.startsWith('/api/medical-record/cases/case-merge/doctor-reports/confirmed?')) {
        return jsonResponse({
          items: confirmedOnce ? [confirmedDetailPayload.summary] : [],
          nextBeforeVersion: null,
        });
      }
      if (url === '/api/medical-record/cases/case-merge/doctor-reports/confirmed/conf-1') {
        return jsonResponse(confirmedDetailPayload);
      }
      if (
        url === '/api/medical-record/cases/case-merge/doctor-reports/ai/rep-merge-1/draft' &&
        init?.method === 'PUT'
      ) {
        savedDraftRevision = 1;
        return jsonResponse({
          id: 'draft-1',
          aiReportId: 'rep-merge-1',
          ownerId: DOCTOR_USER.id,
          revision: 1,
          content: confirmedDetailPayload.content,
          savedAt: '2026-12-23T11:25:00Z',
        });
      }
      if (
        url ===
          '/api/medical-record/cases/case-merge/doctor-reports/ai/rep-merge-1/draft/confirm' &&
        init?.method === 'POST'
      ) {
        confirmedOnce = true;
        return jsonResponse(confirmedDetailPayload, 201);
      }
      return jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404);
    });

    const firstRender = render(
      <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
        <ReportWorkspace caseId="case-merge" />
      </AuthProvider>,
    );

    // 1. Default view when unconfirmed: AI preliminary report
    expect(await screen.findByText('Bản AI sơ bộ')).toBeInTheDocument();
    expect(screen.getByTestId('report-edit-btn')).toBeInTheDocument();

    // 2. Click "Chỉnh sửa báo cáo" -> inline edit mode
    fireEvent.click(screen.getByTestId('report-edit-btn'));
    await screen.findByText('Duyệt & chỉnh sửa báo cáo của bác sĩ');
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Lưu nháp' })).toBeEnabled();
    });

    // Make unsaved change and click Cancel -> shows unsaved warning dialog
    const notesInput = screen.getByLabelText('Ghi chú bổ sung của bác sĩ');
    fireEvent.change(notesInput, { target: { value: 'Đã kiểm tra lâm sàng.' } });
    fireEvent.click(screen.getByTestId('doctor-edit-cancel-btn'));
    expect(
      await screen.findByRole('dialog', { name: 'Hủy chỉnh sửa báo cáo?' }),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Tiếp tục chỉnh sửa' }));

    // 3. Save draft and confirm -> automatically switches to confirmed view
    fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp' }));
    await screen.findByText(/Đã lưu nháp bác sĩ/i);
    fireEvent.click(screen.getByRole('button', { name: /Xác nhận báo cáo/i }));

    expect(await screen.findByTestId('confirmed-report-card')).toBeInTheDocument();
    expect(screen.getByText('Đã xác nhận ✓')).toBeInTheDocument();

    // 4. Switch between Confirmed and AI Original via Version History drawer
    fireEvent.click(screen.getByTestId('report-open-history-btn'));
    const historyDialog = await screen.findByRole('dialog', { name: 'Lịch sử phiên bản báo cáo' });
    fireEvent.click(
      historyDialog.querySelector('button:has(strong)')
        ? screen.getAllByRole('button', { name: /Bản AI v1/i })[0]
        : screen.getByRole('button', { name: /Bản AI v1/i }),
    );
    expect(await screen.findByTestId('report-document-card')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('report-open-history-btn'));
    await screen.findByRole('dialog', { name: 'Lịch sử phiên bản báo cáo' });
    fireEvent.click(screen.getByRole('button', { name: /Bản xác nhận v1/i }));
    expect(await screen.findByTestId('confirmed-report-card')).toBeInTheDocument();

    // 5. Re-mount (reopen case) -> defaults to Confirmed report
    firstRender.unmount();
    render(
      <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
        <ReportWorkspace caseId="case-merge" />
      </AuthProvider>,
    );
    expect(await screen.findByTestId('confirmed-report-card')).toBeInTheDocument();
    expect(screen.getByText('Đã xác nhận ✓')).toBeInTheDocument();
  }, 15000);
});
