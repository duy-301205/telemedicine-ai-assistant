import { StrictMode } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClientError } from '../authentication/apiClient';
import * as api from './api';
import { ConsultationWorkspace } from './ConsultationWorkspace';
import type { ZoomEmbeddedLoader } from './ZoomMeetingPanel';

const CASE_ID = '11111111-1111-1111-1111-111111111111';
const CASE_ID_2 = '99999999-9999-9999-9999-999999999999';
const CONFIRMED_ID = '33333333-3333-3333-3333-333333333333';
const CONSULTATION_ID = '44444444-4444-4444-4444-444444444444';

const mockUseAuth = vi.fn();

vi.mock('../authentication/useAuth', () => ({
  useAuth: () => mockUseAuth(),
}));

function makeConfirmedSummary(): api.ConfirmedSummary {
  return {
    id: CONFIRMED_ID,
    version: 1,
    aiReportId: '22222222-2222-2222-2222-222222222222',
    confirmedBy: 'doc-1',
    confirmedAt: '2026-12-08T00:00:00Z',
    isCurrent: true,
    source: {
      aiReportId: '22222222-2222-2222-2222-222222222222',
      stale: false,
      isCurrent: true,
      generatorChanged: false,
      canConfirm: true,
    },
  };
}

function makeDoctorConsultation(
  state: api.ConsultationState,
  overrides: Partial<api.ConsultationDoctor> = {},
): api.ConsultationDoctor {
  return {
    summary: {
      id: CONSULTATION_ID,
      sequence: 1,
      state,
      createdAt: '2026-12-08T00:00:00Z',
      startedAt: state === 'PREPARING' ? null : '2026-12-08T00:05:00Z',
      completedAt: state === 'COMPLETED' ? '2026-12-08T00:20:00Z' : null,
    },
    hostDoctorId: 'doc-1',
    confirmedReport: makeConfirmedSummary(),
    revision: state === 'PREPARING' ? 2 : state === 'IN_PROGRESS' ? 3 : 4,
    meeting: {
      linked: true,
      observation: 'UNKNOWN',
      observedAt: null,
      meetingKey: 'room-a',
    },
    outcome:
      state === 'COMPLETED'
        ? {
            notes: 'Ghi chú',
            result: 'Kết luận cuối',
            savedBy: 'doc-1',
            savedAt: '2026-12-08T00:20:00Z',
          }
        : null,
    canManage: true,
    canRequestJoin: state === 'IN_PROGRESS',
    ...overrides,
  };
}

describe('ConsultationWorkspace & ZoomMeetingPanel (T015)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.defineProperty(window, 'innerWidth', {
      writable: true,
      configurable: true,
      value: 1280,
    });
    mockUseAuth.mockReturnValue({
      status: 'authenticated',
      user: { id: 'doc-1', role: 'DOCTOR', displayName: 'BS. A' },
      sessionId: 'sess-1',
      authorizedRequest: <T,>(fn: (token: string) => Promise<T>) => fn('token-1'),
    });
  });

  it('handles full consultation lifecycle, lazy SDK join, local leave without completing, and outcome complete', async () => {
    const preparing = makeDoctorConsultation('PREPARING');
    const inProgress = makeDoctorConsultation('IN_PROGRESS');
    const completed = makeDoctorConsultation('COMPLETED');

    let currentConsultation: api.ConsultationDoctor | null = null;

    const listMock = vi.spyOn(api, 'listConsultations').mockImplementation(async () => ({
      items: currentConsultation ? [currentConsultation] : [],
      nextBeforeSequence: null,
    }));
    vi.spyOn(api, 'listConfirmedDoctorReports').mockResolvedValue({
      items: [makeConfirmedSummary()],
      nextBeforeVersion: null,
    });
    vi.spyOn(api, 'getConsultation').mockImplementation(async () => {
      if (!currentConsultation) {
        throw new Error('Not found');
      }
      return currentConsultation;
    });
    vi.spyOn(api, 'getConfirmedDoctorReport').mockResolvedValue({
      summary: makeConfirmedSummary(),
      draftId: 'draft-1',
      draftRevision: 1,
      content: { edits: [], notes: null },
      statements: [
        {
          statementId: 'stmt-1',
          text: 'Nhận định đã xác nhận.',
          origin: 'AI_GENERATED',
          evidenceIds: ['ev-1'],
        },
      ],
      schemaVersion: 1,
    });
    const createMock = vi.spyOn(api, 'createConsultation').mockImplementation(async () => {
      currentConsultation = preparing;
      return preparing;
    });
    const startMock = vi.spyOn(api, 'startConsultation').mockImplementation(async () => {
      currentConsultation = inProgress;
      return inProgress;
    });
    const completeMock = vi.spyOn(api, 'completeConsultation').mockImplementation(async () => {
      currentConsultation = completed;
      return completed;
    });
    vi.spyOn(api, 'issueConsultationJoinConfig').mockResolvedValue({
      mode: 'EMBEDDED',
      meetingNumber: '123456789',
      signature: 'sig-1',
      passcode: 'pass-1',
      displayName: 'BS. A',
      expiresAt: '2026-12-08T01:00:00Z',
      actorRole: 'HOST',
      zak: 'zak-1',
    });

    const initMock = vi.fn().mockResolvedValue(undefined);
    const joinMock = vi.fn().mockResolvedValue(undefined);
    const leaveMock = vi.fn().mockResolvedValue(undefined);
    const destroyMock = vi.fn();
    const loadZoomSdk: ZoomEmbeddedLoader = vi.fn().mockResolvedValue({
      createClient: () => ({
        init: initMock,
        join: joinMock,
        leaveMeeting: leaveMock,
      }),
      destroyClient: destroyMock,
    });

    const { unmount } = render(
      <StrictMode>
        <ConsultationWorkspace caseId={CASE_ID} loadZoomSdk={loadZoomSdk} />
      </StrictMode>,
    );

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Tạo phiên hội chẩn từ bản xác nhận hiện hành' }),
      ).toBeInTheDocument();
    });

    fireEvent.click(
      screen.getByRole('button', { name: 'Tạo phiên hội chẩn từ bản xác nhận hiện hành' }),
    );
    await waitFor(() => {
      expect(createMock).toHaveBeenCalledTimes(1);
      expect(screen.getByRole('button', { name: 'Bắt đầu hội chẩn' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Bắt đầu hội chẩn' }));
    await waitFor(() => {
      expect(startMock).toHaveBeenCalledTimes(1);
      expect(
        screen.getByRole('button', { name: 'Mở phòng họp Zoom trong trang' }),
      ).toBeInTheDocument();
    });

    // Lazy SDK is NOT loaded before user clicks join.
    expect(loadZoomSdk).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Mở phòng họp Zoom trong trang' }));
    await waitFor(() => {
      expect(loadZoomSdk).toHaveBeenCalledTimes(1);
      expect(initMock).toHaveBeenCalledTimes(1);
      expect(joinMock).toHaveBeenCalledWith(
        expect.objectContaining({
          meetingNumber: '123456789',
          zak: 'zak-1',
        }),
      );
      expect(screen.getByText('SDK: Đang kết nối')).toBeInTheDocument();
    });

    // Leaving Zoom does NOT complete the business consultation.
    fireEvent.click(screen.getByRole('button', { name: 'Rời khung Zoom (giữ phiên hội chẩn)' }));
    await waitFor(() => {
      expect(leaveMock).toHaveBeenCalled();
      expect(destroyMock).toHaveBeenCalled();
      expect(screen.getByText('SDK: Đã rời cuộc họp')).toBeInTheDocument();
    });
    expect(completeMock).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText(/Kết quả hội chẩn/i), {
      target: { value: 'Kết luận cuối' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Hoàn tất hội chẩn' }));
    await waitFor(() => {
      expect(completeMock).toHaveBeenCalledTimes(1);
      expect(screen.getByText('Đã kết thúc (COMPLETED)')).toBeInTheDocument();
    });
    expect(listMock).toHaveBeenCalled();
    unmount();
  }, 15_000);

  it('triggers host OAuth redirect on ZOOM_HOST_AUTH_REQUIRED and cleans up SDK on case change', async () => {
    const inProgress = makeDoctorConsultation('IN_PROGRESS');
    vi.spyOn(api, 'listConsultations').mockResolvedValue({
      items: [inProgress],
      nextBeforeSequence: null,
    });
    vi.spyOn(api, 'listConfirmedDoctorReports').mockResolvedValue({
      items: [makeConfirmedSummary()],
      nextBeforeVersion: null,
    });
    vi.spyOn(api, 'getConsultation').mockResolvedValue(inProgress);
    vi.spyOn(api, 'getConfirmedDoctorReport').mockRejectedValue(new Error('skip'));

    const joinMockApi = vi
      .spyOn(api, 'issueConsultationJoinConfig')
      .mockRejectedValueOnce(
        new ApiClientError({
          message: 'Host auth required',
          kind: 'http',
          category: 'conflict',
          status: 409,
          code: 'ZOOM_HOST_AUTH_REQUIRED',
        }),
      )
      .mockResolvedValueOnce({
        mode: 'EMBEDDED',
        meetingNumber: '123456789',
        signature: 'sig-2',
        passcode: 'pass-1',
        displayName: 'BS. A',
        expiresAt: '2026-12-08T01:00:00Z',
        actorRole: 'PARTICIPANT',
      });
    vi.spyOn(api, 'beginConsultationZoomAuthorization').mockResolvedValue({
      authorizationUrl: 'https://zoom.us/oauth/authorize?state=test-state',
      expiresAt: '2026-12-08T00:10:00Z',
    });

    const onNavigateExternal = vi.fn();
    const leaveMock = vi.fn().mockResolvedValue(undefined);
    const destroyMock = vi.fn();
    const loadZoomSdk: ZoomEmbeddedLoader = vi.fn().mockResolvedValue({
      createClient: () => ({
        init: vi.fn().mockResolvedValue(undefined),
        join: vi.fn().mockResolvedValue(undefined),
        leaveMeeting: leaveMock,
      }),
      destroyClient: destroyMock,
    });

    const { rerender } = render(
      <ConsultationWorkspace
        caseId={CASE_ID}
        onNavigateExternal={onNavigateExternal}
        loadZoomSdk={loadZoomSdk}
      />,
    );

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Mở phòng họp Zoom trong trang' }),
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Mở phòng họp Zoom trong trang' }));
    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Ủy quyền tài khoản Zoom chủ trì (OAuth)' }),
      ).toBeInTheDocument();
    });
    fireEvent.click(
      screen.getByRole('button', { name: 'Ủy quyền tài khoản Zoom chủ trì (OAuth)' }),
    );
    await waitFor(() => {
      expect(onNavigateExternal).toHaveBeenCalledWith(
        'https://zoom.us/oauth/authorize?state=test-state',
      );
    });

    // Participant join succeeds and cleans up SDK when caseId changes.
    fireEvent.click(screen.getByRole('button', { name: 'Mở phòng họp Zoom trong trang' }));
    await waitFor(() => {
      expect(joinMockApi).toHaveBeenCalledTimes(2);
      expect(screen.getByText('SDK: Đang kết nối')).toBeInTheDocument();
    });

    rerender(
      <ConsultationWorkspace
        caseId={CASE_ID_2}
        onNavigateExternal={onNavigateExternal}
        loadZoomSdk={loadZoomSdk}
      />,
    );
    await waitFor(() => {
      expect(leaveMock).toHaveBeenCalled();
      expect(destroyMock).toHaveBeenCalled();
    });
  });

  it('shows mobile Meeting Link fallback at 390px and summary-only view for STAFF', async () => {
    Object.defineProperty(window, 'innerWidth', {
      writable: true,
      configurable: true,
      value: 390,
    });

    const inProgress = makeDoctorConsultation('IN_PROGRESS');
    vi.spyOn(api, 'listConsultations').mockResolvedValue({
      items: [inProgress],
      nextBeforeSequence: null,
    });
    vi.spyOn(api, 'listConfirmedDoctorReports').mockResolvedValue({
      items: [makeConfirmedSummary()],
      nextBeforeVersion: null,
    });
    vi.spyOn(api, 'getConsultation').mockResolvedValue(inProgress);
    vi.spyOn(api, 'getConfirmedDoctorReport').mockRejectedValue(new Error('skip'));
    vi.spyOn(api, 'issueConsultationJoinConfig').mockResolvedValue({
      mode: 'LINK',
      url: 'https://zoom.us/j/123456789',
    });

    const { unmount } = render(<ConsultationWorkspace caseId={CASE_ID} />);
    await waitFor(() => {
      expect(screen.getByText(/Màn hình hẹp \/ thiết bị di động/i)).toBeInTheDocument();
    });
    expect(
      screen.queryByRole('button', { name: 'Mở phòng họp Zoom trong trang' }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Lấy Meeting Link dự phòng' }));
    await waitFor(() => {
      expect(screen.getByRole('link', { name: 'Mở Zoom Meeting Link' })).toHaveAttribute(
        'href',
        'https://zoom.us/j/123456789',
      );
    });
    unmount();

    // STAFF sees summary-only view without Meeting Link or join controls.
    mockUseAuth.mockReturnValue({
      status: 'authenticated',
      user: { id: 'staff-1', role: 'STAFF', displayName: 'NV. A' },
      sessionId: 'sess-staff',
      authorizedRequest: <T,>(fn: (token: string) => Promise<T>) => fn('token-staff'),
    });
    const staffSummary: api.ConsultationStaff = { summary: inProgress.summary };
    vi.spyOn(api, 'listConsultations').mockResolvedValue({
      items: [staffSummary],
      nextBeforeSequence: null,
    });
    vi.spyOn(api, 'getConsultation').mockResolvedValue(staffSummary);

    render(<ConsultationWorkspace caseId={CASE_ID} />);
    await waitFor(() => {
      expect(screen.getByText(/Chế độ xem tóm tắt dành cho STAFF/i)).toBeInTheDocument();
    });
    expect(
      screen.queryByRole('button', { name: 'Lấy Meeting Link dự phòng' }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Hoàn tất hội chẩn' })).not.toBeInTheDocument();
  });

  it('keeps embedded Zoom SDK mounted when opening and closing quick-reference X-ray drawer', async () => {
    const inProgress = makeDoctorConsultation('IN_PROGRESS');
    vi.spyOn(api, 'listConsultations').mockResolvedValue({
      items: [inProgress],
      nextBeforeSequence: null,
    });
    vi.spyOn(api, 'listConfirmedDoctorReports').mockResolvedValue({
      items: [makeConfirmedSummary()],
      nextBeforeVersion: null,
    });
    vi.spyOn(api, 'getConsultation').mockResolvedValue(inProgress);
    vi.spyOn(api, 'getConfirmedDoctorReport').mockResolvedValue({
      summary: makeConfirmedSummary(),
      draftId: 'draft-1',
      draftRevision: 1,
      content: { edits: [], notes: null },
      statements: [],
      schemaVersion: 1,
    });
    vi.spyOn(api, 'issueConsultationJoinConfig').mockResolvedValue({
      mode: 'EMBEDDED',
      meetingNumber: '123456789',
      signature: 'sig-1',
      passcode: 'pass-1',
      displayName: 'BS. A',
      expiresAt: '2026-12-08T01:00:00Z',
      actorRole: 'HOST',
      zak: 'zak-1',
    });

    const destroyClientMock = vi.fn();
    const loader: ZoomEmbeddedLoader = async () => ({
      createClient: () => ({
        init: vi.fn().mockResolvedValue(undefined),
        join: vi.fn().mockResolvedValue(undefined),
        leaveMeeting: vi.fn().mockResolvedValue(undefined),
      }),
      destroyClient: destroyClientMock,
    });

    render(
      <ConsultationWorkspace
        caseId={CASE_ID}
        caseDetail={{
          id: CASE_ID,
          created_at: '2026-12-08T00:00:00Z',
          can_manage_access: true,
          document: null,
        }}
        loadZoomSdk={loader}
      />,
    );

    fireEvent.click(await screen.findByRole('button', { name: 'Mở phòng họp Zoom trong trang' }));
    await waitFor(() => {
      expect(screen.getByText('SDK: Đang kết nối')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Xem nhanh Ảnh X-quang' }));
    expect(
      await screen.findByRole('dialog', { name: 'Xem nhanh ảnh X-quang & kết quả AI' }),
    ).toBeInTheDocument();
    expect(destroyClientMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: 'Đóng ngăn kéo' }));
    expect(
      screen.queryByRole('dialog', { name: 'Xem nhanh ảnh X-quang & kết quả AI' }),
    ).not.toBeInTheDocument();
    expect(screen.getByText('SDK: Đang kết nối')).toBeInTheDocument();
    expect(destroyClientMock).not.toHaveBeenCalled();
  });
});
