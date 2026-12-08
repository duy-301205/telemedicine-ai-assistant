import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClientError } from '../authentication/apiClient';
import {
  beginConsultationZoomAuthorization,
  completeConsultation,
  completeConsultationZoomAuthorizationUrl,
  confirmDoctorReport,
  createConsultation,
  exportConfirmedDoctorReport,
  formatConsultationError,
  getConfirmedDoctorReport,
  getConsultation,
  getDoctorReportWorkspace,
  isConsultationDoctor,
  isConsultationStaff,
  issueConsultationJoinConfig,
  listConfirmedDoctorReports,
  listConsultations,
  saveConsultationOutcome,
  saveDoctorReportDraft,
  startConsultation,
  updateConsultationPreparation,
} from './api';

const CASE_ID = '11111111-1111-1111-1111-111111111111';
const AI_ID = '22222222-2222-2222-2222-222222222222';
const CONFIRMED_ID = '33333333-3333-3333-3333-333333333333';
const CONSULTATION_ID = '44444444-4444-4444-4444-444444444444';
const TOKEN = 'access-token-synthetic';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('consultations typed API client (T013)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('calls doctor report workspace, draft save, confirm, history, and detail with exact headers', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        jsonResponse({
          selectedSource: null,
          currentConfirmed: null,
          ownDraft: null,
          canEdit: true,
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          id: 'draft-1',
          aiReportId: AI_ID,
          ownerId: 'doc-1',
          revision: 1,
          content: { edits: [], notes: 'Ghi chú' },
          savedAt: '2026-12-08T00:00:00Z',
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            summary: {
              id: CONFIRMED_ID,
              version: 1,
              aiReportId: AI_ID,
              confirmedBy: 'doc-1',
              confirmedAt: '2026-12-08T00:01:00Z',
              isCurrent: true,
              source: {
                aiReportId: AI_ID,
                stale: false,
                isCurrent: true,
                generatorChanged: false,
                canConfirm: true,
              },
            },
            draftId: 'draft-1',
            draftRevision: 1,
            content: { edits: [], notes: 'Ghi chú' },
            statements: [],
            schemaVersion: 1,
          },
          201,
        ),
      )
      .mockResolvedValueOnce(jsonResponse({ items: [], nextBeforeVersion: 3 }))
      .mockResolvedValueOnce(
        jsonResponse({
          summary: {
            id: CONFIRMED_ID,
            version: 1,
            aiReportId: AI_ID,
            confirmedBy: 'doc-1',
            confirmedAt: '2026-12-08T00:01:00Z',
            isCurrent: true,
            source: {
              aiReportId: AI_ID,
              stale: false,
              isCurrent: true,
              generatorChanged: false,
              canConfirm: true,
            },
          },
          draftId: 'draft-1',
          draftRevision: 1,
          content: { edits: [], notes: null },
          statements: [],
          schemaVersion: 1,
        }),
      );

    await getDoctorReportWorkspace(TOKEN, CASE_ID, { aiReportId: AI_ID });
    const draft = await saveDoctorReportDraft(
      TOKEN,
      CASE_ID,
      AI_ID,
      { expectedRevision: 0, content: { edits: [], notes: 'Ghi chú' } },
      { idempotencyKey: '11111111-1111-4111-8111-111111111111' },
    );
    const confirmed = await confirmDoctorReport(
      TOKEN,
      CASE_ID,
      AI_ID,
      { expectedDraftRevision: 1, expectedCurrentConfirmedReportId: null },
      { idempotencyKey: '22222222-2222-4222-8222-222222222222' },
    );
    const hist = await listConfirmedDoctorReports(TOKEN, CASE_ID, { beforeVersion: 5, limit: 10 });
    const detail = await getConfirmedDoctorReport(TOKEN, CASE_ID, CONFIRMED_ID);

    expect(draft.revision).toBe(1);
    expect(confirmed.summary.id).toBe(CONFIRMED_ID);
    expect(hist.nextBeforeVersion).toBe(3);
    expect(detail.summary.version).toBe(1);

    expect(fetchMock).toHaveBeenCalledTimes(5);
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      `/api/medical-record/cases/${CASE_ID}/doctor-reports?aiReportId=${AI_ID}`,
    );
    const draftInit = fetchMock.mock.calls[1]?.[1] as RequestInit;
    const draftHeaders = draftInit.headers as Headers;
    expect(draftInit.method).toBe('PUT');
    expect(draftHeaders.get('X-CSRF-Protection')).toBe('1');
    expect(draftHeaders.get('Idempotency-Key')).toBe('11111111-1111-4111-8111-111111111111');
    expect(draftHeaders.get('Authorization')).toBe(`Bearer ${TOKEN}`);

    expect(fetchMock.mock.calls[3]?.[0]).toBe(
      `/api/medical-record/cases/${CASE_ID}/doctor-reports/confirmed?beforeVersion=5&limit=10`,
    );
  });

  it('downloads confirmed PDF/JSON with filename sanitization and rejects mismatched content-type', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response('%PDF-1.4', {
          status: 200,
          headers: {
            'Content-Type': 'application/pdf',
            'Content-Disposition': 'attachment; filename="../evil.pdf"',
          },
        }),
      )
      .mockResolvedValueOnce(
        new Response('<html>bad</html>', {
          status: 200,
          headers: { 'Content-Type': 'text/html' },
        }),
      );

    const pdf = await exportConfirmedDoctorReport(TOKEN, CASE_ID, CONFIRMED_ID, 'pdf');
    expect(pdf.contentType).toBe('application/pdf');
    expect(pdf.filename).toBe(`doctor-report-${CONFIRMED_ID}.pdf`);

    await expect(exportConfirmedDoctorReport(TOKEN, CASE_ID, CONFIRMED_ID, 'json')).rejects.toThrow(
      ApiClientError,
    );
  });

  it('supports all consultation lifecycle, Zoom join/OAuth operations, and STAFF/DOCTOR type guards', async () => {
    const doctorRead = {
      summary: {
        id: CONSULTATION_ID,
        sequence: 1,
        state: 'IN_PROGRESS' as const,
        createdAt: '2026-12-08T00:00:00Z',
        startedAt: '2026-12-08T00:01:00Z',
        completedAt: null,
      },
      hostDoctorId: 'doc-1',
      confirmedReport: {
        id: CONFIRMED_ID,
        version: 1,
        aiReportId: AI_ID,
        confirmedBy: 'doc-1',
        confirmedAt: '2026-12-08T00:00:00Z',
        isCurrent: true,
        source: {
          aiReportId: AI_ID,
          stale: false,
          isCurrent: true,
          generatorChanged: false,
          canConfirm: true,
        },
      },
      revision: 2,
      meeting: {
        linked: true,
        observation: 'UNKNOWN' as const,
        observedAt: null,
        meetingKey: 'room-a',
      },
      outcome: null,
      canManage: true,
      canRequestJoin: true,
    };
    const staffRead = { summary: doctorRead.summary };

    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(jsonResponse({ items: [staffRead], nextBeforeSequence: null }))
      .mockResolvedValueOnce(jsonResponse(doctorRead, 201))
      .mockResolvedValueOnce(jsonResponse(doctorRead))
      .mockResolvedValueOnce(jsonResponse(doctorRead))
      .mockResolvedValueOnce(jsonResponse(doctorRead))
      .mockResolvedValueOnce(jsonResponse(doctorRead))
      .mockResolvedValueOnce(jsonResponse(doctorRead))
      .mockResolvedValueOnce(
        jsonResponse({
          mode: 'EMBEDDED',
          meetingNumber: '123456789',
          signature: 'jwt-sig',
          passcode: 'pass',
          displayName: 'BS. A',
          expiresAt: '2026-12-08T01:00:00Z',
          actorRole: 'PARTICIPANT',
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          authorizationUrl: 'https://zoom.us/oauth/authorize?state=abc',
          expiresAt: '2026-12-08T00:05:00Z',
        }),
      );

    const list = await listConsultations(TOKEN, CASE_ID, { beforeSequence: 4, limit: 5 });
    expect(isConsultationStaff(list.items[0]!)).toBe(true);
    expect(isConsultationDoctor(list.items[0]!)).toBe(false);

    const created = await createConsultation(TOKEN, CASE_ID, { confirmedReportId: CONFIRMED_ID });
    expect(isConsultationDoctor(created)).toBe(true);
    await getConsultation(TOKEN, CASE_ID, CONSULTATION_ID);
    await updateConsultationPreparation(TOKEN, CASE_ID, CONSULTATION_ID, {
      expectedRevision: 1,
      confirmedReportId: CONFIRMED_ID,
      meetingKey: 'room-a',
    });
    await startConsultation(TOKEN, CASE_ID, CONSULTATION_ID, { expectedRevision: 2 });
    await saveConsultationOutcome(TOKEN, CASE_ID, CONSULTATION_ID, {
      expectedRevision: 3,
      notes: 'Ghi chú',
      result: null,
    });
    await completeConsultation(TOKEN, CASE_ID, CONSULTATION_ID, {
      expectedRevision: 4,
      notes: null,
      result: 'Kết luận hội chẩn',
    });
    const join = await issueConsultationJoinConfig(TOKEN, CASE_ID, CONSULTATION_ID, {
      mode: 'EMBEDDED',
    });
    expect(join.mode === 'EMBEDDED' && join.actorRole).toBe('PARTICIPANT');
    const oauth = await beginConsultationZoomAuthorization(TOKEN, CASE_ID, CONSULTATION_ID);
    expect(oauth.authorizationUrl).toContain('https://zoom.us/oauth/authorize');

    expect(completeConsultationZoomAuthorizationUrl({ state: 'st', code: 'cd' })).toBe(
      '/api/medical-record/consultations/zoom-oauth/callback?state=st&code=cd',
    );
    expect(fetchMock).toHaveBeenCalledTimes(9);
  });

  it('normalizes 409/503 errors without auto-retrying mutations and supports AbortSignal cancellation', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        jsonResponse({ code: 'ZOOM_HOST_AUTH_REQUIRED', message: 'Host auth required' }, 409),
      );

    await expect(
      issueConsultationJoinConfig(TOKEN, CASE_ID, CONSULTATION_ID, { mode: 'EMBEDDED' }),
    ).rejects.toMatchObject({
      code: 'ZOOM_HOST_AUTH_REQUIRED',
      status: 409,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    expect(
      formatConsultationError(
        new ApiClientError({
          message: 'Host auth required',
          kind: 'http',
          category: 'conflict',
          status: 409,
          code: 'ZOOM_HOST_AUTH_REQUIRED',
        }),
      ),
    ).toContain('Zoom chủ trì');

    fetchMock.mockRejectedValueOnce(new DOMException('The operation was aborted.', 'AbortError'));
    const controller = new AbortController();
    controller.abort();
    await expect(
      getDoctorReportWorkspace(TOKEN, CASE_ID, { signal: controller.signal }),
    ).rejects.toMatchObject({ name: 'AbortError' });
  });
});
