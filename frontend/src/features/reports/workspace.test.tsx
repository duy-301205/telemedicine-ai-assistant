import { StrictMode } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { TokenResponse, User } from '../authentication/apiClient';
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
          text: `Triệu chứng v${version}: Ho khan 5 ngày`,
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
    await screen.findByText(/Triệu chứng v1: Ho khan 5 ngày/);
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
});
