import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClientError } from '../authentication/apiClient';
import type { ReportDetail } from '../reports/api';
import * as api from './api';
import { DoctorReportEditor } from './DoctorReportEditor';

const CASE_ID = '11111111-1111-1111-1111-111111111111';
const AI_ID = '22222222-2222-2222-2222-222222222222';
const CONFIRMED_ID = '33333333-3333-3333-3333-333333333333';

const mockUseAuth = vi.fn();

vi.mock('../authentication/useAuth', () => ({
  useAuth: () => mockUseAuth(),
}));

function makeAiReport(): ReportDetail {
  return {
    isCurrent: true,
    stale: false,
    generatorChanged: false,
    report: {
      id: AI_ID,
      version: 1,
      createdAt: '2026-12-08T00:00:00Z',
      status: 'preliminary_mock',
      generator: { id: 'mock', version: '1' },
      caseId: CASE_ID,
      schemaVersion: 1,
      warning: 'Báo cáo sơ bộ (Mock AI).',
      provenance: [],
      statements: [
        {
          id: 'stmt-1',
          group: 'symptoms',
          text: 'Ho khan kéo dài 2 tuần.',
          evidenceIds: ['ev-1'],
        },
      ],
      gaps: [],
      checklist: [],
      evidence: [],
    },
  };
}

function makeConfirmedDetail(version = 1, isCurrent = true): api.ConfirmedDetail {
  return {
    summary: {
      id: CONFIRMED_ID,
      version,
      aiReportId: AI_ID,
      confirmedBy: 'doc-1',
      confirmedAt: '2026-12-08T00:10:00Z',
      isCurrent,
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
    content: {
      edits: [{ statementId: 'stmt-1', replacement: 'Nhận định bác sĩ đã xác nhận.' }],
      notes: 'Theo dõi thêm.',
    },
    statements: [
      {
        statementId: 'stmt-1',
        text: 'Nhận định bác sĩ đã xác nhận.',
        origin: 'DOCTOR_AUTHORED',
        evidenceIds: [],
      },
    ],
    schemaVersion: 1,
  };
}

describe('DoctorReportEditor & ConfirmedReportViewer (T014)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockUseAuth.mockReturnValue({
      status: 'authenticated',
      user: { id: 'doc-1', role: 'DOCTOR', displayName: 'BS. A' },
      sessionId: 'sess-1',
      authorizedRequest: <T,>(fn: (token: string, signal?: AbortSignal) => Promise<T>) =>
        fn('token-1'),
    });
  });

  it.each([false, true])(
    'edits, saves and confirms an immutable report (partial %s)',
    async (partial) => {
      const selected = makeAiReport();
      if (partial)
        selected.report.checklist.push({
          id: 'chk-mt1-partial',
          reason: 'unverified',
          text: 'Cần đối chiếu triệu chứng.',
        });
      vi.spyOn(api, 'getDoctorReportWorkspace').mockResolvedValue({
        selectedSource: {
          aiReportId: AI_ID,
          stale: false,
          isCurrent: true,
          generatorChanged: false,
          canConfirm: true,
        },
        currentConfirmed: null,
        ownDraft: null,
        canEdit: true,
      });
      vi.spyOn(api, 'listConfirmedDoctorReports').mockResolvedValue({
        items: [],
        nextBeforeVersion: null,
      });
      const saveMock = vi.spyOn(api, 'saveDoctorReportDraft').mockResolvedValue({
        id: 'draft-1',
        aiReportId: AI_ID,
        ownerId: 'doc-1',
        revision: 1,
        content: {
          edits: [{ statementId: 'stmt-1', replacement: 'Nhận định bác sĩ đã xác nhận.' }],
          notes: 'Theo dõi thêm.',
        },
        savedAt: '2026-12-08T00:05:00Z',
      });
      const confirmedDetail = makeConfirmedDetail(1, true);
      const confirmMock = vi.spyOn(api, 'confirmDoctorReport').mockResolvedValue(confirmedDetail);
      vi.spyOn(api, 'getConfirmedDoctorReport').mockResolvedValue(confirmedDetail);

      const onConfirmedChange = vi.fn();
      render(
        <DoctorReportEditor
          caseId={CASE_ID}
          selectedAiReport={selected}
          onConfirmedChange={onConfirmedChange}
        />,
      );

      await waitFor(() => {
        expect(screen.getByText(/Bản AI gốc \(bất biến\)/i)).toBeInTheDocument();
      });

      fireEvent.click(screen.getByRole('button', { name: 'Bác sĩ chỉnh sửa' }));
      expect(screen.queryByText(/Evidence:|ev-1|stmt-1/)).not.toBeInTheDocument();
      fireEvent.change(screen.getByLabelText(/Nội dung bác sĩ biên soạn/i), {
        target: { value: 'Nhận định bác sĩ đã xác nhận.' },
      });
      fireEvent.change(screen.getByLabelText(/Ghi chú bổ sung của bác sĩ/i), {
        target: { value: 'Theo dõi thêm.' },
      });

      fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp bác sĩ' }));
      await waitFor(() => {
        expect(saveMock).toHaveBeenCalledTimes(1);
        expect(screen.getByText(/Đã lưu nháp bác sĩ \(revision 1\)/i)).toBeInTheDocument();
      });

      if (partial) {
        expect(screen.getByRole('button', { name: /Xác nhận báo cáo/i })).toBeDisabled();
        fireEvent.click(screen.getByRole('checkbox', { name: /Tôi đã đối chiếu/ }));
      }
      fireEvent.click(screen.getByRole('button', { name: /Xác nhận báo cáo/i }));
      await waitFor(() => {
        expect(confirmMock).toHaveBeenCalledTimes(1);
        if (partial) expect(confirmMock.mock.calls[0][3].partialReviewed).toBe(true);
        expect(screen.getByText('Bản bác sĩ xác nhận v1')).toBeInTheDocument();
        expect(
          screen.queryByText(/Không gắn citation AI cho nội dung bác sĩ chỉnh sửa/i),
        ).not.toBeInTheDocument();
        expect(screen.getAllByText('Bác sĩ chỉnh sửa').length).toBeGreaterThan(0);
      });
      expect(onConfirmedChange).toHaveBeenCalledWith(confirmedDetail.summary);
    },
  );

  it('preserves unsaved edits on 409 DOCTOR_DRAFT_CHANGED and disables confirm when stale', async () => {
    vi.spyOn(api, 'getDoctorReportWorkspace').mockResolvedValue({
      selectedSource: {
        aiReportId: AI_ID,
        stale: true,
        isCurrent: false,
        generatorChanged: false,
        canConfirm: false,
      },
      currentConfirmed: null,
      ownDraft: {
        id: 'draft-1',
        aiReportId: AI_ID,
        ownerId: 'doc-1',
        revision: 1,
        content: { edits: [], notes: 'Bản cũ' },
        savedAt: '2026-12-08T00:00:00Z',
      },
      canEdit: true,
    });
    vi.spyOn(api, 'listConfirmedDoctorReports').mockResolvedValue({
      items: [],
      nextBeforeVersion: null,
    });
    vi.spyOn(api, 'saveDoctorReportDraft').mockRejectedValue(
      new ApiClientError({
        message: 'Draft changed',
        kind: 'http',
        category: 'conflict',
        status: 409,
        code: 'DOCTOR_DRAFT_CHANGED',
      }),
    );

    render(<DoctorReportEditor caseId={CASE_ID} selectedAiReport={makeAiReport()} />);

    await waitFor(() => {
      expect(screen.getByText(/Nguồn dữ liệu hoặc phiên bản AI đã thay đổi/i)).toBeInTheDocument();
    });

    const confirmBtn = screen.getByRole('button', { name: /Xác nhận báo cáo/i });
    expect(confirmBtn).toBeDisabled();

    const notesInput = screen.getByLabelText(/Ghi chú bổ sung của bác sĩ/i) as HTMLTextAreaElement;
    fireEvent.change(notesInput, { target: { value: 'Nội dung chưa kịp lưu' } });
    fireEvent.click(screen.getByRole('button', { name: 'Lưu nháp bác sĩ' }));

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Tải lại bản nháp mới nhất từ máy chủ' }),
      ).toBeInTheDocument();
    });
    expect(notesInput.value).toBe('Nội dung chưa kịp lưu');
  });

  it('handles STAFF read-only view and 409 DOCTOR_REPORT_EXPORT_CHANGED without switching version', async () => {
    const confirmedDetail = makeConfirmedDetail(2, true);
    vi.spyOn(api, 'getDoctorReportWorkspace').mockResolvedValue({
      selectedSource: null,
      currentConfirmed: confirmedDetail.summary,
      ownDraft: null,
      canEdit: false,
    });
    vi.spyOn(api, 'listConfirmedDoctorReports').mockResolvedValue({
      items: [confirmedDetail.summary],
      nextBeforeVersion: null,
    });
    vi.spyOn(api, 'getConfirmedDoctorReport').mockResolvedValue(confirmedDetail);

    // STAFF cannot edit or export.
    mockUseAuth.mockReturnValue({
      status: 'authenticated',
      user: { id: 'staff-1', role: 'STAFF', displayName: 'NV. A' },
      sessionId: 'sess-staff',
      authorizedRequest: <T,>(fn: (token: string, signal?: AbortSignal) => Promise<T>) =>
        fn('token-staff'),
    });

    const { unmount } = render(
      <DoctorReportEditor caseId={CASE_ID} selectedAiReport={makeAiReport()} />,
    );
    await waitFor(() => {
      expect(screen.getByText('Bản bác sĩ xác nhận v2')).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: 'Lưu nháp bác sĩ' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Xuất PDF' })).not.toBeInTheDocument();
    unmount();

    // DOCTOR sees export buttons and handles 409 export conflict cleanly.
    mockUseAuth.mockReturnValue({
      status: 'authenticated',
      user: { id: 'doc-1', role: 'DOCTOR', displayName: 'BS. A' },
      sessionId: 'sess-doc',
      authorizedRequest: <T,>(fn: (token: string, signal?: AbortSignal) => Promise<T>) =>
        fn('token-doc'),
    });
    vi.spyOn(api, 'exportConfirmedDoctorReport').mockRejectedValue(
      new ApiClientError({
        message: 'Export changed',
        kind: 'http',
        category: 'conflict',
        status: 409,
        code: 'DOCTOR_REPORT_EXPORT_CHANGED',
      }),
    );

    render(<DoctorReportEditor caseId={CASE_ID} selectedAiReport={makeAiReport()} />);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Xuất PDF' })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole('button', { name: 'Xuất PDF' }));
    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: 'Tải lại phiên bản xác nhận' }),
      ).toBeInTheDocument();
    });
    expect(screen.getByText('Bản bác sĩ xác nhận v2')).toBeInTheDocument();
  });
});
