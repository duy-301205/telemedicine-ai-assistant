import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ConfirmationDialog,
  EmptyState,
  ErrorState,
  LoadingState,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import type { ReportDetail, ReportGroup } from '../reports/api';
import {
  confirmDoctorReport,
  createIdempotencyKey,
  formatConsultationError,
  getConfirmedDoctorReport,
  getDoctorReportWorkspace,
  listConfirmedDoctorReports,
  saveDoctorReportDraft,
  type ConfirmedDetail,
  type ConfirmedSummary,
  type DoctorContent,
  type DoctorEdit,
  type DoctorWorkspace,
} from './api';
import { ConfirmedReportViewer } from './ConfirmedReportViewer';

export interface DoctorReportEditorProps {
  caseId: string;
  selectedAiReport: ReportDetail | null;
  hideConfirmedSection?: boolean;
  onCancelEdit?: () => void;
  onDirtyChange?: (dirty: boolean) => void;
  onConfirmedDetail?: (confirmed: ConfirmedDetail) => void;
  onCaseLostAccess?: () => void;
  onConfirmedChange?: (summary: ConfirmedSummary | null) => void;
}

type StatementMode = 'keep_ai' | 'edit_doctor' | 'exclude';

const GROUP_LABELS: { key: ReportGroup; label: string }[] = [
  { key: 'symptoms', label: '1. Triệu chứng' },
  { key: 'medical_history', label: '2. Tiền sử' },
  { key: 'medications', label: '3. Thuốc' },
  { key: 'allergies', label: '4. Dị ứng' },
  { key: 'lab_test_times', label: '5. Thời điểm xét nghiệm' },
  { key: 'xray', label: '6. Kết quả X-quang' },
];

interface StatementDraftState {
  mode: StatementMode;
  replacement: string;
}

function buildInitialEditorState(
  aiReport: ReportDetail | null,
  draftContent: DoctorContent | null | undefined,
): { statements: Record<string, StatementDraftState>; notes: string } {
  const statements: Record<string, StatementDraftState> = {};
  const editById = new Map<string, string | null>();
  for (const edit of draftContent?.edits ?? []) {
    editById.set(edit.statementId, edit.replacement);
  }
  for (const stmt of aiReport?.report.statements ?? []) {
    if (!editById.has(stmt.id)) {
      statements[stmt.id] = { mode: 'keep_ai', replacement: stmt.text };
    } else {
      const replacement = editById.get(stmt.id) ?? null;
      if (replacement === null) {
        statements[stmt.id] = { mode: 'exclude', replacement: stmt.text };
      } else {
        statements[stmt.id] = { mode: 'edit_doctor', replacement };
      }
    }
  }
  return {
    statements,
    notes: draftContent?.notes ?? '',
  };
}

function buildDoctorContent(
  aiReport: ReportDetail | null,
  statements: Record<string, StatementDraftState>,
  notes: string,
): { content: DoctorContent; validationError: string | null } {
  const edits: DoctorEdit[] = [];
  for (const [index, stmt] of (aiReport?.report.statements ?? []).entries()) {
    const entry = statements[stmt.id];
    if (!entry || entry.mode === 'keep_ai') {
      continue;
    }
    if (entry.mode === 'exclude') {
      edits.push({ statementId: stmt.id, replacement: null });
      continue;
    }
    const trimmed = entry.replacement.trim();
    if (!trimmed) {
      return {
        content: { edits: [], notes: null },
        validationError: `Nhận định ${index + 1} đang ở chế độ chỉnh sửa bác sĩ nhưng nội dung trống.`,
      };
    }
    edits.push({ statementId: stmt.id, replacement: trimmed });
  }
  const trimmedNotes = notes.trim();
  return {
    content: {
      edits,
      notes: trimmedNotes ? trimmedNotes : null,
    },
    validationError: null,
  };
}

export function DoctorReportEditor({
  caseId,
  selectedAiReport,
  hideConfirmedSection = false,
  onCancelEdit,
  onDirtyChange,
  onConfirmedDetail,
  onCaseLostAccess,
  onConfirmedChange,
}: DoctorReportEditorProps) {
  const { status: authStatus, user, sessionId, authorizedRequest } = useAuth();
  const isDoctor = user?.role === 'DOCTOR';

  const [workspace, setWorkspace] = useState<DoctorWorkspace | null>(null);
  const [confirmedHistory, setConfirmedHistory] = useState<ConfirmedSummary[]>([]);
  const [nextBeforeVersion, setNextBeforeVersion] = useState<number | null>(null);
  const [selectedConfirmedDetail, setSelectedConfirmedDetail] = useState<ConfirmedDetail | null>(
    null,
  );

  const [statementEdits, setStatementEdits] = useState<Record<string, StatementDraftState>>({});
  const [notes, setNotes] = useState('');
  const [dirty, setDirty] = useState(false);
  const [showCancelConfirm, setShowCancelConfirm] = useState(false);

  const [loading, setLoading] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [draftConflict, setDraftConflict] = useState(false);

  const mountedRef = useRef(true);
  const scopeEpochRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  const saveKeyRef = useRef<string | null>(null);
  const confirmKeyRef = useRef<string | null>(null);

  const aiReportId = selectedAiReport?.report.id;
  const contextKey = `${caseId}:${aiReportId ?? ''}:${sessionId ?? ''}`;
  const activeContextRef = useRef(contextKey);
  const selectedAiReportRef = useRef(selectedAiReport);

  useEffect(() => {
    selectedAiReportRef.current = selectedAiReport;
  }, [selectedAiReport]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      scopeEpochRef.current += 1;
      abortControllerRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  useEffect(() => {
    return () => {
      onDirtyChange?.(false);
    };
  }, [onDirtyChange]);

  useEffect(() => {
    if (!dirty) {
      return undefined;
    }
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [dirty]);

  useEffect(() => {
    activeContextRef.current = contextKey;
    saveKeyRef.current = null;
    confirmKeyRef.current = null;
  }, [contextKey]);

  useEffect(() => {
    if (!dirty) {
      return;
    }
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [dirty]);

  const loadWorkspaceAndHistory = useCallback(
    async (options?: { preserveLocalDraft?: boolean; selectConfirmedId?: string | null }) => {
      if (authStatus !== 'authenticated') {
        return;
      }
      const epoch = ++scopeEpochRef.current;
      const expectedContext = contextKey;
      abortControllerRef.current?.abort();
      const controller = new AbortController();
      abortControllerRef.current = controller;

      setLoading(true);
      setLoadError(null);
      setActionError(null);

      try {
        const [ws, hist] = await Promise.all([
          authorizedRequest((token) =>
            getDoctorReportWorkspace(token, caseId, {
              aiReportId,
              signal: controller.signal,
              userActivity: true,
            }),
          ),
          authorizedRequest((token) =>
            listConfirmedDoctorReports(token, caseId, {
              limit: 10,
              signal: controller.signal,
              userActivity: true,
            }),
          ),
        ]);
        if (
          !mountedRef.current ||
          epoch !== scopeEpochRef.current ||
          activeContextRef.current !== expectedContext
        ) {
          return;
        }
        setWorkspace(ws);
        setConfirmedHistory(hist.items);
        setNextBeforeVersion(hist.nextBeforeVersion);
        onConfirmedChange?.(ws.currentConfirmed);

        if (!options?.preserveLocalDraft) {
          const initial = buildInitialEditorState(
            selectedAiReportRef.current,
            ws.ownDraft?.content,
          );
          setStatementEdits(initial.statements);
          setNotes(initial.notes);
          setDirty(false);
          setDraftConflict(false);
          saveKeyRef.current = null;
        }

        const targetConfirmedId =
          options?.selectConfirmedId ?? ws.currentConfirmed?.id ?? hist.items[0]?.id ?? null;
        if (targetConfirmedId) {
          const detail = await authorizedRequest((token) =>
            getConfirmedDoctorReport(token, caseId, targetConfirmedId, {
              signal: controller.signal,
              userActivity: true,
            }),
          );
          if (
            !mountedRef.current ||
            epoch !== scopeEpochRef.current ||
            activeContextRef.current !== expectedContext
          ) {
            return;
          }
          setSelectedConfirmedDetail(detail);
        } else {
          setSelectedConfirmedDetail(null);
        }
      } catch (error: unknown) {
        if (
          !mountedRef.current ||
          epoch !== scopeEpochRef.current ||
          activeContextRef.current !== expectedContext
        ) {
          return;
        }
        if (error instanceof ApiClientError && error.status === 404) {
          onCaseLostAccess?.();
          return;
        }
        setLoadError(formatConsultationError(error));
      } finally {
        if (mountedRef.current && epoch === scopeEpochRef.current) {
          setLoading(false);
        }
      }
    },
    [
      aiReportId,
      authStatus,
      authorizedRequest,
      caseId,
      contextKey,
      onCaseLostAccess,
      onConfirmedChange,
    ],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    void Promise.resolve().then(() => {
      if (mountedRef.current && activeContextRef.current === contextKey) {
        void loadWorkspaceAndHistory();
      }
    });
    return () => {
      abortControllerRef.current?.abort();
    };
  }, [authStatus, contextKey, loadWorkspaceAndHistory]);

  const partialWarning = selectedAiReport?.report.checklist.find(
    (item) => item.id === 'chk-mt1-partial',
  );
  const [reviewedRevision, setReviewedRevision] = useState<string | null>(null);
  const reviewKey = JSON.stringify([
    caseId,
    selectedAiReport?.report.id,
    workspace?.ownDraft?.revision,
  ]);
  const reviewed = reviewedRevision === reviewKey;
  const canConfirm = useMemo(() => {
    if (!isDoctor || !workspace?.canEdit || !workspace.ownDraft || !workspace.selectedSource) {
      return false;
    }
    return (
      (!partialWarning || (reviewed && !!notes.trim())) &&
      workspace.selectedSource.canConfirm &&
      !dirty &&
      !savingDraft &&
      !confirming
    );
  }, [confirming, dirty, isDoctor, savingDraft, workspace, partialWarning, reviewed, notes]);

  async function handleSaveDraft() {
    if (!selectedAiReport || !workspace?.canEdit || savingDraft || confirming) {
      return;
    }
    const { content, validationError } = buildDoctorContent(
      selectedAiReport,
      statementEdits,
      notes,
    );
    if (validationError) {
      setActionError(validationError);
      return;
    }

    const epoch = scopeEpochRef.current;
    const key = saveKeyRef.current ?? createIdempotencyKey();
    saveKeyRef.current = key;

    setSavingDraft(true);
    setActionError(null);
    setActionSuccess(null);
    setDraftConflict(false);

    try {
      const saved = await authorizedRequest((token) =>
        saveDoctorReportDraft(
          token,
          caseId,
          selectedAiReport.report.id,
          {
            expectedRevision: workspace.ownDraft?.revision ?? 0,
            content,
          },
          { idempotencyKey: key, userActivity: true },
        ),
      );
      if (!mountedRef.current || epoch !== scopeEpochRef.current) {
        return;
      }
      saveKeyRef.current = null;
      setWorkspace((prev) => (prev ? { ...prev, ownDraft: saved } : prev));
      setDirty(false);
      setActionSuccess(`Đã lưu nháp bác sĩ (revision ${saved.revision}).`);
    } catch (error: unknown) {
      if (!mountedRef.current || epoch !== scopeEpochRef.current) {
        return;
      }
      if (error instanceof ApiClientError && error.status === 404) {
        onCaseLostAccess?.();
        return;
      }
      if (
        error instanceof ApiClientError &&
        error.status === 409 &&
        error.code === 'DOCTOR_DRAFT_CHANGED'
      ) {
        saveKeyRef.current = null;
        setDraftConflict(true);
      } else if (!(error instanceof ApiClientError && error.category === 'timeout')) {
        saveKeyRef.current = null;
      }
      setActionError(formatConsultationError(error));
    } finally {
      if (mountedRef.current && epoch === scopeEpochRef.current) {
        setSavingDraft(false);
      }
    }
  }

  async function handleConfirm() {
    if (!selectedAiReport || !workspace?.ownDraft || !canConfirm) {
      return;
    }
    const epoch = scopeEpochRef.current;
    const key = confirmKeyRef.current ?? createIdempotencyKey();
    confirmKeyRef.current = key;

    setConfirming(true);
    setActionError(null);
    setActionSuccess(null);

    try {
      const confirmed = await authorizedRequest((token) =>
        confirmDoctorReport(
          token,
          caseId,
          selectedAiReport.report.id,
          {
            expectedDraftRevision: workspace.ownDraft!.revision,
            expectedCurrentConfirmedReportId: workspace.currentConfirmed?.id ?? null,
            ...(partialWarning ? { partialReviewed: reviewed } : {}),
          },
          { idempotencyKey: key, userActivity: true },
        ),
      );
      if (!mountedRef.current || epoch !== scopeEpochRef.current) {
        return;
      }
      confirmKeyRef.current = null;
      setSelectedConfirmedDetail(confirmed);
      onConfirmedChange?.(confirmed.summary);
      onConfirmedDetail?.(confirmed);
      setActionSuccess(`Đã xác nhận báo cáo v${confirmed.summary.version} (bất biến).`);
      if (!hideConfirmedSection) {
        await loadWorkspaceAndHistory({
          preserveLocalDraft: false,
          selectConfirmedId: confirmed.summary.id,
        });
      }
    } catch (error: unknown) {
      if (!mountedRef.current || epoch !== scopeEpochRef.current) {
        return;
      }
      if (error instanceof ApiClientError && error.status === 404) {
        onCaseLostAccess?.();
        return;
      }
      if (!(error instanceof ApiClientError && error.category === 'timeout')) {
        confirmKeyRef.current = null;
      }
      setActionError(formatConsultationError(error));
    } finally {
      if (mountedRef.current && epoch === scopeEpochRef.current) {
        setConfirming(false);
      }
    }
  }

  async function handleSelectConfirmed(confirmedId: string) {
    const epoch = scopeEpochRef.current;
    setLoadingDetail(true);
    setActionError(null);
    try {
      const detail = await authorizedRequest((token) =>
        getConfirmedDoctorReport(token, caseId, confirmedId, {
          userActivity: true,
        }),
      );
      if (!mountedRef.current || epoch !== scopeEpochRef.current) {
        return;
      }
      setSelectedConfirmedDetail(detail);
    } catch (error: unknown) {
      if (!mountedRef.current || epoch !== scopeEpochRef.current) {
        return;
      }
      if (error instanceof ApiClientError && error.status === 404) {
        onCaseLostAccess?.();
        return;
      }
      setActionError(formatConsultationError(error));
    } finally {
      if (mountedRef.current && epoch === scopeEpochRef.current) {
        setLoadingDetail(false);
      }
    }
  }

  async function handleLoadMoreHistory() {
    if (nextBeforeVersion === null || loadingMore) {
      return;
    }
    const epoch = scopeEpochRef.current;
    setLoadingMore(true);
    try {
      const page = await authorizedRequest((token) =>
        listConfirmedDoctorReports(token, caseId, {
          beforeVersion: nextBeforeVersion,
          limit: 10,
          userActivity: true,
        }),
      );
      if (!mountedRef.current || epoch !== scopeEpochRef.current) {
        return;
      }
      setConfirmedHistory((prev) => [...prev, ...page.items]);
      setNextBeforeVersion(page.nextBeforeVersion);
    } catch (error: unknown) {
      if (!mountedRef.current || epoch !== scopeEpochRef.current) {
        return;
      }
      setActionError(formatConsultationError(error));
    } finally {
      if (mountedRef.current && epoch === scopeEpochRef.current) {
        setLoadingMore(false);
      }
    }
  }

  if (loading && !workspace) {
    return <LoadingState message="Đang tải khu vực duyệt & xác nhận báo cáo của bác sĩ..." />;
  }

  if (loadError) {
    return (
      <ErrorState
        message={loadError}
        onRetry={() => void loadWorkspaceAndHistory({ preserveLocalDraft: dirty })}
      />
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
      {isDoctor && (
        <Card>
          <CardHeader
            title="Duyệt & chỉnh sửa báo cáo của bác sĩ"
            subtitle={
              selectedAiReport
                ? `Đối chiếu bản AI sơ bộ v${selectedAiReport.report.version}`
                : 'Chọn hoặc tạo báo cáo AI sơ bộ để bắt đầu duyệt.'
            }
            actions={
              <div className="tm-report-badges">
                {workspace?.ownDraft ? (
                  <Badge variant="info">Nháp rev {workspace.ownDraft.revision}</Badge>
                ) : (
                  <Badge variant="neutral">Chưa có nháp đã lưu</Badge>
                )}
                {dirty && <Badge variant="warning">Chưa lưu thay đổi</Badge>}
                {workspace?.selectedSource?.stale && (
                  <Badge variant="warning">Nguồn AI đã stale</Badge>
                )}
              </div>
            }
          />
          <CardBody>
            {!selectedAiReport ? (
              <EmptyState message="Chưa có báo cáo AI sơ bộ. Hãy tạo báo cáo AI ở phía trên trước khi soạn nháp bác sĩ." />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
                {workspace?.selectedSource && !workspace.selectedSource.canConfirm && (
                  <Alert variant="warning">
                    Nguồn dữ liệu hoặc phiên bản AI đã thay đổi (stale/không phải bản hiện hành).
                    Bạn vẫn có thể lưu nháp đang soạn, nhưng cần tạo lại báo cáo AI hiện hành trước
                    khi xác nhận.
                  </Alert>
                )}

                {actionError && (
                  <Alert variant="danger">
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                      <span>{actionError}</span>
                      {draftConflict && (
                        <div>
                          <Button
                            type="button"
                            size="sm"
                            variant="secondary"
                            onClick={() =>
                              void loadWorkspaceAndHistory({ preserveLocalDraft: false })
                            }
                          >
                            Tải lại bản nháp mới nhất từ máy chủ
                          </Button>
                        </div>
                      )}
                    </div>
                  </Alert>
                )}

                {actionSuccess && <Alert variant="success">{actionSuccess}</Alert>}

                {hideConfirmedSection ? (
                  <div className="tm-report-groups" data-testid="doctor-inline-grouped-editor">
                    {GROUP_LABELS.map(({ key, label }) => {
                      const prefix = label.replace(/^\d+\.\s*/, '') + ':';
                      const groupStmts = selectedAiReport.report.statements.filter(
                        (s) => s.group === key,
                      );
                      return (
                        <div key={key} className="tm-report-group-block">
                          <h4>{label}</h4>
                          {groupStmts.length === 0 ? (
                            <p className="tm-text-muted tm-report-small">Không có dữ kiện.</p>
                          ) : (
                            <ul className="tm-inline-edit-list">
                              {groupStmts.map((stmt) => {
                                const current = statementEdits[stmt.id] ?? {
                                  mode: 'keep_ai' as StatementMode,
                                  replacement: stmt.text,
                                };
                                const displayOriginal = stmt.text.startsWith(prefix)
                                  ? stmt.text.slice(prefix.length).trimStart()
                                  : stmt.text;
                                const displayEdited = current.replacement.startsWith(prefix)
                                  ? current.replacement.slice(prefix.length).trimStart()
                                  : current.replacement;

                                return (
                                  <li key={stmt.id} className="tm-inline-edit-item">
                                    <div className="tm-inline-edit-item__row">
                                      <div className="tm-inline-edit-item__text">
                                        {current.mode === 'exclude' ? (
                                          <span
                                            className="tm-muted"
                                            style={{ textDecoration: 'line-through' }}
                                          >
                                            {displayOriginal}
                                          </span>
                                        ) : current.mode === 'edit_doctor' ? (
                                          <span>{displayEdited}</span>
                                        ) : (
                                          <span>{displayOriginal}</span>
                                        )}{' '}
                                        {current.mode === 'edit_doctor' && (
                                          <Badge variant="primary">Bác sĩ chỉnh sửa</Badge>
                                        )}
                                        {current.mode === 'exclude' && (
                                          <Badge variant="neutral">Đã loại bỏ</Badge>
                                        )}
                                      </div>
                                      <div className="tm-inline-edit-item__actions">
                                        {current.mode === 'keep_ai' && (
                                          <>
                                            <Button
                                              type="button"
                                              size="sm"
                                              variant="secondary"
                                              disabled={loading || !workspace?.canEdit}
                                              onClick={() => {
                                                saveKeyRef.current = null;
                                                setDirty(true);
                                                setStatementEdits((prev) => ({
                                                  ...prev,
                                                  [stmt.id]: {
                                                    mode: 'edit_doctor',
                                                    replacement:
                                                      prev[stmt.id]?.replacement ?? stmt.text,
                                                  },
                                                }));
                                              }}
                                            >
                                              Sửa
                                            </Button>
                                            <Button
                                              type="button"
                                              size="sm"
                                              variant="secondary"
                                              disabled={loading || !workspace?.canEdit}
                                              onClick={() => {
                                                saveKeyRef.current = null;
                                                setDirty(true);
                                                setStatementEdits((prev) => ({
                                                  ...prev,
                                                  [stmt.id]: {
                                                    mode: 'exclude',
                                                    replacement:
                                                      prev[stmt.id]?.replacement ?? stmt.text,
                                                  },
                                                }));
                                              }}
                                            >
                                              Loại bỏ
                                            </Button>
                                          </>
                                        )}
                                        {current.mode === 'edit_doctor' && (
                                          <>
                                            <Button
                                              type="button"
                                              size="sm"
                                              variant="secondary"
                                              disabled={loading || !workspace?.canEdit}
                                              onClick={() => {
                                                saveKeyRef.current = null;
                                                setDirty(true);
                                                setStatementEdits((prev) => ({
                                                  ...prev,
                                                  [stmt.id]: {
                                                    mode: 'keep_ai',
                                                    replacement: stmt.text,
                                                  },
                                                }));
                                              }}
                                            >
                                              Khôi phục AI
                                            </Button>
                                            <Button
                                              type="button"
                                              size="sm"
                                              variant="secondary"
                                              disabled={loading || !workspace?.canEdit}
                                              onClick={() => {
                                                saveKeyRef.current = null;
                                                setDirty(true);
                                                setStatementEdits((prev) => ({
                                                  ...prev,
                                                  [stmt.id]: {
                                                    mode: 'exclude',
                                                    replacement:
                                                      prev[stmt.id]?.replacement ?? stmt.text,
                                                  },
                                                }));
                                              }}
                                            >
                                              Loại bỏ
                                            </Button>
                                          </>
                                        )}
                                        {current.mode === 'exclude' && (
                                          <Button
                                            type="button"
                                            size="sm"
                                            variant="secondary"
                                            disabled={loading || !workspace?.canEdit}
                                            onClick={() => {
                                              saveKeyRef.current = null;
                                              setDirty(true);
                                              setStatementEdits((prev) => ({
                                                ...prev,
                                                [stmt.id]: {
                                                  mode: 'keep_ai',
                                                  replacement: stmt.text,
                                                },
                                              }));
                                            }}
                                          >
                                            Hoàn tác
                                          </Button>
                                        )}
                                      </div>
                                    </div>
                                    {current.mode === 'edit_doctor' && (
                                      <div style={{ marginTop: 'var(--space-2)' }}>
                                        <p
                                          className="tm-muted tm-report-small"
                                          style={{ margin: '0 0 0.25rem' }}
                                        >
                                          <strong>Bản AI gốc:</strong> {displayOriginal}
                                        </p>
                                        <textarea
                                          id={`doctor-edit-${stmt.id}`}
                                          aria-label={`Chỉnh sửa: ${displayOriginal}`}
                                          className="tm-textarea"
                                          rows={2}
                                          value={current.replacement}
                                          disabled={loading || !workspace?.canEdit}
                                          onChange={(event) => {
                                            saveKeyRef.current = null;
                                            setDirty(true);
                                            const value = event.target.value;
                                            setStatementEdits((prev) => ({
                                              ...prev,
                                              [stmt.id]: {
                                                mode: 'edit_doctor',
                                                replacement: value,
                                              },
                                            }));
                                          }}
                                        />
                                      </div>
                                    )}
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div className="tm-consultation-editor-list">
                    {selectedAiReport.report.statements.map((stmt, index) => {
                      const current = statementEdits[stmt.id] ?? {
                        mode: 'keep_ai' as StatementMode,
                        replacement: stmt.text,
                      };
                      return (
                        <div key={stmt.id} className="tm-consultation-editor-item">
                          <div className="tm-consultation-statement-item__head">
                            <span>Nhận định {index + 1}</span>
                            <Badge variant={current.mode === 'keep_ai' ? 'info' : 'primary'}>
                              {current.mode === 'keep_ai'
                                ? 'AI sơ bộ'
                                : current.mode === 'edit_doctor'
                                  ? 'Bác sĩ chỉnh sửa'
                                  : 'Loại bỏ'}
                            </Badge>
                          </div>
                          <p className="tm-muted tm-report-small">
                            <strong>Bản AI gốc (bất biến):</strong> {stmt.text}
                          </p>
                          <div
                            className="tm-consultation-mode-row"
                            role="group"
                            aria-label={`Chế độ nhận định ${index + 1}`}
                          >
                            <Button
                              type="button"
                              size="sm"
                              variant={current.mode === 'keep_ai' ? 'primary' : 'secondary'}
                              disabled={loading || !workspace?.canEdit}
                              onClick={() => {
                                saveKeyRef.current = null;
                                setDirty(true);
                                setStatementEdits((prev) => ({
                                  ...prev,
                                  [stmt.id]: { mode: 'keep_ai', replacement: stmt.text },
                                }));
                              }}
                            >
                              Giữ nguyên AI
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant={current.mode === 'edit_doctor' ? 'primary' : 'secondary'}
                              disabled={loading || !workspace?.canEdit}
                              onClick={() => {
                                saveKeyRef.current = null;
                                setDirty(true);
                                setStatementEdits((prev) => ({
                                  ...prev,
                                  [stmt.id]: {
                                    mode: 'edit_doctor',
                                    replacement: prev[stmt.id]?.replacement ?? stmt.text,
                                  },
                                }));
                              }}
                            >
                              Bác sĩ chỉnh sửa
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant={current.mode === 'exclude' ? 'danger' : 'secondary'}
                              disabled={loading || !workspace?.canEdit}
                              onClick={() => {
                                saveKeyRef.current = null;
                                setDirty(true);
                                setStatementEdits((prev) => ({
                                  ...prev,
                                  [stmt.id]: {
                                    mode: 'exclude',
                                    replacement: prev[stmt.id]?.replacement ?? stmt.text,
                                  },
                                }));
                              }}
                            >
                              Loại bỏ nhận định
                            </Button>
                          </div>
                          {current.mode === 'edit_doctor' && (
                            <div style={{ marginTop: 'var(--space-2)' }}>
                              <label
                                htmlFor={`doctor-edit-${stmt.id}`}
                                className="tm-field-label"
                                style={{ display: 'block', marginBottom: '0.25rem' }}
                              >
                                Nội dung bác sĩ biên soạn cho nhận định {index + 1} — không tự gắn
                                citation AI
                              </label>
                              <textarea
                                id={`doctor-edit-${stmt.id}`}
                                className="tm-textarea"
                                rows={3}
                                value={current.replacement}
                                disabled={loading || !workspace?.canEdit}
                                onChange={(event) => {
                                  saveKeyRef.current = null;
                                  setDirty(true);
                                  const value = event.target.value;
                                  setStatementEdits((prev) => ({
                                    ...prev,
                                    [stmt.id]: { mode: 'edit_doctor', replacement: value },
                                  }));
                                }}
                              />
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                <div>
                  {partialWarning && (
                    <div role="alert">
                      <strong>{partialWarning.text}</strong>
                      <p>
                        Ghi cách xử lý phần thiếu vào ghi chú, lưu bản nháp rồi xác nhận đã đối
                        chiếu.
                      </p>
                      <label>
                        <input
                          type="checkbox"
                          checked={reviewed}
                          disabled={
                            dirty ||
                            !workspace?.ownDraft ||
                            !notes.trim() ||
                            confirming ||
                            savingDraft
                          }
                          onChange={(e) => setReviewedRevision(e.target.checked ? reviewKey : null)}
                        />{' '}
                        Tôi đã đối chiếu hồ sơ gốc và xử lý các cảnh báo trên.
                      </label>
                    </div>
                  )}
                  <label
                    htmlFor={`doctor-notes-${caseId}`}
                    className="tm-field-label"
                    style={{ display: 'block', marginBottom: '0.25rem' }}
                  >
                    Ghi chú bổ sung của bác sĩ
                  </label>
                  <textarea
                    id={`doctor-notes-${caseId}`}
                    className="tm-textarea"
                    rows={3}
                    placeholder="Nhập ghi chú đối chiếu lâm sàng của bác sĩ..."
                    value={notes}
                    disabled={loading || !workspace?.canEdit}
                    onChange={(event) => {
                      saveKeyRef.current = null;
                      setDirty(true);
                      setNotes(event.target.value);
                    }}
                  />
                </div>

                <div className="tm-report-badges">
                  {onCancelEdit && (
                    <Button
                      type="button"
                      variant="secondary"
                      disabled={savingDraft || confirming}
                      onClick={() => {
                        if (dirty) {
                          setShowCancelConfirm(true);
                        } else {
                          onCancelEdit();
                        }
                      }}
                      data-testid="doctor-edit-cancel-btn"
                    >
                      Hủy
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={loading || !workspace?.canEdit || savingDraft || confirming}
                    onClick={() => void handleSaveDraft()}
                  >
                    {savingDraft
                      ? 'Đang lưu nháp...'
                      : onCancelEdit
                        ? 'Lưu nháp'
                        : 'Lưu nháp bác sĩ'}
                  </Button>
                  <Button
                    type="button"
                    variant="primary"
                    disabled={!canConfirm}
                    onClick={() => void handleConfirm()}
                  >
                    {confirming
                      ? 'Đang xác nhận...'
                      : workspace?.ownDraft
                        ? `Xác nhận báo cáo (từ nháp rev ${workspace.ownDraft.revision})`
                        : 'Xác nhận báo cáo'}
                  </Button>
                  {dirty && (
                    <span className="tm-muted tm-report-small">
                      Lưu nháp trước khi xác nhận báo cáo.
                    </span>
                  )}
                </div>
              </div>
            )}
          </CardBody>
        </Card>
      )}

      {showCancelConfirm && onCancelEdit && (
        <ConfirmationDialog
          title="Hủy chỉnh sửa báo cáo?"
          message="Bạn có thay đổi chưa được lưu. Nếu hủy bây giờ, các chỉnh sửa chưa lưu sẽ bị mất."
          confirmLabel="Hủy chỉnh sửa"
          cancelLabel="Tiếp tục chỉnh sửa"
          destructive
          onConfirm={() => {
            setShowCancelConfirm(false);
            setDirty(false);
            onCancelEdit();
          }}
          onCancel={() => setShowCancelConfirm(false)}
        />
      )}

      {!hideConfirmedSection && (
        <div className="tm-report-layout">
          <div className="tm-report-main">
            {loadingDetail ? (
              <LoadingState message="Đang tải chi tiết bản xác nhận..." />
            ) : selectedConfirmedDetail ? (
              <ConfirmedReportViewer
                caseId={caseId}
                detail={selectedConfirmedDetail}
                canExport={isDoctor}
                onCaseLostAccess={onCaseLostAccess}
                onReloadRequested={() =>
                  void loadWorkspaceAndHistory({ preserveLocalDraft: dirty })
                }
              />
            ) : (
              <Card>
                <CardBody>
                  <EmptyState message="Chưa có bản báo cáo nào được bác sĩ xác nhận cho ca bệnh này." />
                </CardBody>
              </Card>
            )}
          </div>

          <aside className="tm-report-aside">
            <Card>
              <CardHeader
                title="Lịch sử bản xác nhận"
                subtitle="Chọn phiên bản để xem chi tiết hoặc xuất PDF/JSON."
              />
              <CardBody>
                {confirmedHistory.length === 0 ? (
                  <EmptyState message="Chưa có phiên bản xác nhận nào." />
                ) : (
                  <ul className="tm-report-history-list">
                    {confirmedHistory.map((item) => {
                      const active = selectedConfirmedDetail?.summary.id === item.id;
                      return (
                        <li key={item.id}>
                          <button
                            type="button"
                            className={`tm-report-history-btn ${active ? 'tm-report-history-btn--active' : ''}`}
                            onClick={() => void handleSelectConfirmed(item.id)}
                          >
                            <div className="tm-report-history-btn__top">
                              <strong>Bản xác nhận v{item.version}</strong>
                              <div className="tm-report-badges">
                                {item.isCurrent && <Badge variant="success">Hiện hành</Badge>}
                                {item.source.stale && <Badge variant="warning">Stale</Badge>}
                              </div>
                            </div>
                            <div className="tm-muted tm-report-small">
                              {new Date(item.confirmedAt).toLocaleString('vi-VN')}
                            </div>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
                {nextBeforeVersion !== null && (
                  <div style={{ marginTop: 'var(--space-3)' }}>
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      disabled={loadingMore}
                      onClick={() => void handleLoadMoreHistory()}
                    >
                      {loadingMore ? 'Đang tải...' : 'Tải thêm lịch sử xác nhận'}
                    </Button>
                  </div>
                )}
              </CardBody>
            </Card>
          </aside>
        </div>
      )}
    </div>
  );
}
