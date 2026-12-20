import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  Drawer,
  EmptyState,
  ErrorState,
  LoadingState,
  type BadgeVariant,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import type { CaseDetail } from '../medical-record/apiClient';
import { PdfViewer } from '../medical-record/PdfViewer';
import { StructuredRecordPanel } from '../medical-record/StructuredRecordPanel';
import { XrayWorkspace } from '../xray/XrayWorkspace';
import {
  beginConsultationZoomAuthorization,
  completeConsultation,
  createConsultation,
  createIdempotencyKey,
  formatConsultationError,
  getConfirmedDoctorReport,
  getConsultation,
  issueConsultationJoinConfig,
  listConfirmedDoctorReports,
  listConsultations,
  saveConsultationOutcome,
  startConsultation,
  updateConsultationPreparation,
  isConsultationDoctor,
  type ConfirmedDetail,
  type ConfirmedSummary,
  type ConsultationDoctor,
  type ConsultationRead,
  type ConsultationState,
  type ZoomHostJoin,
  type ZoomLinkJoin,
  type ZoomParticipantJoin,
} from './api';
import { ZoomMeetingPanel, type ZoomEmbeddedLoader } from './ZoomMeetingPanel';

export interface ConsultationWorkspaceProps {
  caseId: string;
  caseDetail?: CaseDetail | null;
  onCaseLostAccess?: () => void;
  onNavigateExternal?: (url: string) => void;
  loadZoomSdk?: ZoomEmbeddedLoader;
}

const STATE_META: Record<ConsultationState, { label: string; variant: BadgeVariant }> = {
  PREPARING: { label: 'Chuẩn bị (PREPARING)', variant: 'warning' },
  IN_PROGRESS: { label: 'Đang hội chẩn (IN_PROGRESS)', variant: 'info' },
  COMPLETED: { label: 'Đã kết thúc (COMPLETED)', variant: 'success' },
};

const defaultNavigateExternal = (url: string) => {
  window.location.assign(url);
};

function formatShortId(id: string): string {
  return id.length <= 14 ? id : `${id.slice(0, 8)}…${id.slice(-4)}`;
}

export function ConsultationWorkspace({
  caseId,
  caseDetail = null,
  onCaseLostAccess,
  onNavigateExternal = defaultNavigateExternal,
  loadZoomSdk,
}: ConsultationWorkspaceProps) {
  const { status: authStatus, user, sessionId, authorizedRequest } = useAuth();
  const isDoctor = user?.role === 'DOCTOR';

  const [historyItems, setHistoryItems] = useState<ConsultationRead[]>([]);
  const [nextBeforeSequence, setNextBeforeSequence] = useState<number | null>(null);
  const [selectedConsultation, setSelectedConsultation] = useState<ConsultationRead | null>(null);
  const [confirmedOptions, setConfirmedOptions] = useState<ConfirmedSummary[]>([]);
  const [pinnedReportDetail, setPinnedReportDetail] = useState<ConfirmedDetail | null>(null);

  const [meetingKeyInput, setMeetingKeyInput] = useState('');
  const [selectedConfirmedId, setSelectedConfirmedId] = useState('');
  const [outcomeNotes, setOutcomeNotes] = useState('');
  const [outcomeResult, setOutcomeResult] = useState('');

  const [embeddedConfig, setEmbeddedConfig] = useState<ZoomHostJoin | ZoomParticipantJoin | null>(
    null,
  );
  const [linkConfig, setLinkConfig] = useState<ZoomLinkJoin | null>(null);
  const [needsHostOAuth, setNeedsHostOAuth] = useState(false);

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const contextKey = `${caseId}:${sessionId ?? ''}`;
  const [quickRefState, setQuickRefState] = useState<{
    contextKey: string;
    mode: 'record' | 'xray' | 'report' | null;
    page: number;
  }>({ contextKey, mode: null, page: 1 });
  const quickReference = quickRefState.contextKey === contextKey ? quickRefState.mode : null;
  const quickPdfPage = quickRefState.contextKey === contextKey ? quickRefState.page : 1;

  const mountedRef = useRef(true);
  const activeContextRef = useRef(contextKey);
  const epochRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  const mutationKeyRef = useRef<Record<string, string | null>>({});

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortControllerRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    activeContextRef.current = contextKey;
    mutationKeyRef.current = {};
  }, [contextKey]);

  const applySelectedConsultation = useCallback(
    async (read: ConsultationRead | null, signal?: AbortSignal) => {
      setSelectedConsultation(read);
      setEmbeddedConfig(null);
      setLinkConfig(null);
      setNeedsHostOAuth(false);
      if (read && isConsultationDoctor(read)) {
        setSelectedConfirmedId(read.confirmedReport.id);
        setMeetingKeyInput(read.meeting.meetingKey ?? '');
        setOutcomeNotes(read.outcome?.notes ?? '');
        setOutcomeResult(read.outcome?.result ?? '');
        try {
          const detail = await authorizedRequest((token) =>
            getConfirmedDoctorReport(token, caseId, read.confirmedReport.id, {
              signal,
              userActivity: true,
            }),
          );
          if (mountedRef.current && activeContextRef.current === contextKey) {
            setPinnedReportDetail(detail);
          }
        } catch {
          if (mountedRef.current && activeContextRef.current === contextKey) {
            setPinnedReportDetail(null);
          }
        }
      } else {
        setPinnedReportDetail(null);
      }
    },
    [authorizedRequest, caseId, contextKey],
  );

  const loadWorkspace = useCallback(
    async (selectId?: string) => {
      if (authStatus !== 'authenticated') {
        return;
      }
      const epoch = ++epochRef.current;
      const expectedContext = contextKey;
      abortControllerRef.current?.abort();
      const controller = new AbortController();
      abortControllerRef.current = controller;

      setLoading(true);
      setLoadError(null);
      setActionError(null);

      try {
        const [hist, confirmed] = await Promise.all([
          authorizedRequest((token) =>
            listConsultations(token, caseId, {
              limit: 10,
              signal: controller.signal,
              userActivity: true,
            }),
          ),
          authorizedRequest((token) =>
            listConfirmedDoctorReports(token, caseId, {
              limit: 20,
              signal: controller.signal,
              userActivity: true,
            }),
          ),
        ]);
        if (
          !mountedRef.current ||
          epoch !== epochRef.current ||
          activeContextRef.current !== expectedContext
        ) {
          return;
        }
        setHistoryItems(hist.items);
        setNextBeforeSequence(hist.nextBeforeSequence);
        setConfirmedOptions(confirmed.items);

        const targetId = selectId ?? hist.items[0]?.summary.id ?? null;
        if (targetId) {
          const detail = await authorizedRequest((token) =>
            getConsultation(token, caseId, targetId, {
              signal: controller.signal,
              userActivity: true,
            }),
          );
          if (
            !mountedRef.current ||
            epoch !== epochRef.current ||
            activeContextRef.current !== expectedContext
          ) {
            return;
          }
          await applySelectedConsultation(detail, controller.signal);
        } else {
          setSelectedConfirmedId(confirmed.items.find((c) => c.isCurrent)?.id ?? '');
          await applySelectedConsultation(null, controller.signal);
        }
      } catch (error: unknown) {
        if (
          !mountedRef.current ||
          epoch !== epochRef.current ||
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
        if (mountedRef.current && epoch === epochRef.current) {
          setLoading(false);
        }
      }
    },
    [
      applySelectedConsultation,
      authStatus,
      authorizedRequest,
      caseId,
      contextKey,
      onCaseLostAccess,
    ],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    void Promise.resolve().then(() => {
      if (mountedRef.current && activeContextRef.current === contextKey) {
        void loadWorkspace();
      }
    });
    return () => {
      abortControllerRef.current?.abort();
    };
  }, [authStatus, contextKey, loadWorkspace]);

  const activeUnfinished = historyItems.find(
    (item) => item.summary.state === 'PREPARING' || item.summary.state === 'IN_PROGRESS',
  );
  const currentConfirmed = confirmedOptions.find((item) => item.isCurrent) ?? null;

  async function runMutation(
    actionName: string,
    fn: (token: string, idempotencyKey: string) => Promise<ConsultationDoctor>,
    successMessage: string,
  ) {
    if (busyAction !== null) {
      return;
    }
    const epoch = epochRef.current;
    const expectedContext = contextKey;
    const key = mutationKeyRef.current[actionName] ?? createIdempotencyKey();
    mutationKeyRef.current[actionName] = key;

    setBusyAction(actionName);
    setActionError(null);
    setActionSuccess(null);

    try {
      const updated = await authorizedRequest((token) => fn(token, key));
      if (
        !mountedRef.current ||
        epoch !== epochRef.current ||
        activeContextRef.current !== expectedContext
      ) {
        return;
      }
      mutationKeyRef.current[actionName] = null;
      setActionSuccess(successMessage);
      await loadWorkspace(updated.summary.id);
    } catch (error: unknown) {
      if (
        !mountedRef.current ||
        epoch !== epochRef.current ||
        activeContextRef.current !== expectedContext
      ) {
        return;
      }
      if (error instanceof ApiClientError && error.status === 404) {
        onCaseLostAccess?.();
        return;
      }
      if (!(error instanceof ApiClientError && error.category === 'timeout')) {
        mutationKeyRef.current[actionName] = null;
      }
      setActionError(formatConsultationError(error));
    } finally {
      if (mountedRef.current && activeContextRef.current === expectedContext) {
        setBusyAction(null);
      }
    }
  }

  async function handleJoin(mode: 'EMBEDDED' | 'LINK') {
    if (!selectedConsultation || !isConsultationDoctor(selectedConsultation) || busyAction) {
      return;
    }
    const epoch = epochRef.current;
    const expectedContext = contextKey;
    setBusyAction(`join-${mode}`);
    setActionError(null);
    setActionSuccess(null);
    setNeedsHostOAuth(false);

    try {
      const config = await authorizedRequest((token) =>
        issueConsultationJoinConfig(
          token,
          caseId,
          selectedConsultation.summary.id,
          { mode },
          { userActivity: true },
        ),
      );
      if (
        !mountedRef.current ||
        epoch !== epochRef.current ||
        activeContextRef.current !== expectedContext
      ) {
        return;
      }
      if (config.mode === 'LINK') {
        setLinkConfig(config);
      } else {
        setEmbeddedConfig(config);
      }
    } catch (error: unknown) {
      if (
        !mountedRef.current ||
        epoch !== epochRef.current ||
        activeContextRef.current !== expectedContext
      ) {
        return;
      }
      if (error instanceof ApiClientError && error.status === 404) {
        onCaseLostAccess?.();
        return;
      }
      if (
        error instanceof ApiClientError &&
        error.status === 409 &&
        error.code === 'ZOOM_HOST_AUTH_REQUIRED'
      ) {
        setNeedsHostOAuth(true);
      }
      setActionError(formatConsultationError(error));
    } finally {
      if (mountedRef.current && epoch === epochRef.current) {
        setBusyAction(null);
      }
    }
  }

  async function handleStartHostOAuth() {
    if (!selectedConsultation || !isConsultationDoctor(selectedConsultation) || busyAction) {
      return;
    }
    const epoch = epochRef.current;
    const expectedContext = contextKey;
    setBusyAction('host-oauth');
    setActionError(null);
    try {
      const started = await authorizedRequest((token) =>
        beginConsultationZoomAuthorization(token, caseId, selectedConsultation.summary.id, {
          userActivity: true,
        }),
      );
      if (
        !mountedRef.current ||
        epoch !== epochRef.current ||
        activeContextRef.current !== expectedContext
      ) {
        return;
      }
      onNavigateExternal(started.authorizationUrl);
    } catch (error: unknown) {
      if (
        !mountedRef.current ||
        epoch !== epochRef.current ||
        activeContextRef.current !== expectedContext
      ) {
        return;
      }
      setActionError(formatConsultationError(error));
    } finally {
      if (mountedRef.current && epoch === epochRef.current) {
        setBusyAction(null);
      }
    }
  }

  async function handleLoadMore() {
    if (nextBeforeSequence === null || busyAction) {
      return;
    }
    setBusyAction('load-more');
    try {
      const page = await authorizedRequest((token) =>
        listConsultations(token, caseId, {
          beforeSequence: nextBeforeSequence,
          limit: 10,
          userActivity: true,
        }),
      );
      if (mountedRef.current && activeContextRef.current === contextKey) {
        setHistoryItems((prev) => [...prev, ...page.items]);
        setNextBeforeSequence(page.nextBeforeSequence);
      }
    } catch (error: unknown) {
      if (mountedRef.current && activeContextRef.current === contextKey) {
        setActionError(formatConsultationError(error));
      }
    } finally {
      if (mountedRef.current) {
        setBusyAction(null);
      }
    }
  }

  if (loading && historyItems.length === 0) {
    return <LoadingState message="Đang tải không gian hội chẩn trực tuyến..." />;
  }

  if (loadError) {
    return <ErrorState message={loadError} onRetry={() => void loadWorkspace()} />;
  }

  const doctorView =
    selectedConsultation && isConsultationDoctor(selectedConsultation)
      ? selectedConsultation
      : null;

  const isLiveInProgress = doctorView?.summary.state === 'IN_PROGRESS';

  const summaryCard = doctorView && (
    <Card>
      <CardHeader
        title={`Phiên hội chẩn #${doctorView.summary.sequence}`}
        subtitle={`Chủ trì: ${formatShortId(doctorView.hostDoctorId)}`}
        actions={
          <div className="tm-report-badges">
            <Badge variant={STATE_META[doctorView.summary.state].variant}>
              {STATE_META[doctorView.summary.state].label}
            </Badge>
            <Badge variant="neutral">Báo cáo ghim: v{doctorView.confirmedReport.version}</Badge>
          </div>
        }
      />
      <CardBody>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
          <dl className="tm-consultation-meta-strip">
            <div className="tm-consultation-meta-item">
              <dt>Báo cáo xác nhận được ghim</dt>
              <dd className="tm-mono" title={doctorView.confirmedReport.id}>
                v{doctorView.confirmedReport.version}
              </dd>
            </div>
            <div className="tm-consultation-meta-item">
              <dt>Phòng Zoom liên kết</dt>
              <dd>
                {doctorView.meeting.linked
                  ? `${doctorView.meeting.meetingKey ?? 'Đã gắn'} (Zoom: ${doctorView.meeting.observation})`
                  : 'Chưa gắn phòng Zoom'}
              </dd>
            </div>
          </dl>

          {(caseDetail || pinnedReportDetail) && (
            <div className="tm-report-badges">
              {caseDetail && (
                <>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={!caseDetail.document}
                    onClick={() => setQuickRefState({ contextKey, mode: 'record', page: 1 })}
                  >
                    Xem nhanh Hồ sơ PDF
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    onClick={() => setQuickRefState({ contextKey, mode: 'xray', page: 1 })}
                  >
                    Xem nhanh Ảnh X-quang
                  </Button>
                </>
              )}
              {pinnedReportDetail && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => setQuickRefState({ contextKey, mode: 'report', page: 1 })}
                >
                  {`Xem nhanh Báo cáo đã ghim (v${pinnedReportDetail.summary.version})`}
                </Button>
              )}
            </div>
          )}

          {doctorView.summary.state === 'PREPARING' && doctorView.canManage && (
            <div className="tm-consultation-prep-box">
              <h3>Chuẩn bị phiên & liên kết phòng Zoom</h3>
              <div className="tm-consultation-prep-fields">
                <div className="tm-consultation-form-row">
                  <label htmlFor={`prep-report-${caseId}`} className="tm-field-label">
                    Báo cáo xác nhận ghim
                  </label>
                  <select
                    id={`prep-report-${caseId}`}
                    className="tm-input"
                    value={selectedConfirmedId}
                    onChange={(event) => setSelectedConfirmedId(event.target.value)}
                  >
                    {confirmedOptions.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        v{opt.version} {opt.isCurrent ? '(Hiện hành)' : '(Lịch sử)'}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="tm-consultation-form-row">
                  <label htmlFor={`prep-meeting-${caseId}`} className="tm-field-label">
                    Mã bí danh phòng Zoom (meetingKey)
                  </label>
                  <input
                    id={`prep-meeting-${caseId}`}
                    type="text"
                    className="tm-input"
                    placeholder="Ví dụ: room-a"
                    value={meetingKeyInput}
                    onChange={(event) => setMeetingKeyInput(event.target.value)}
                  />
                </div>
              </div>
              <div className="tm-report-badges">
                <Button
                  type="button"
                  variant="secondary"
                  disabled={busyAction !== null || !selectedConfirmedId}
                  onClick={() =>
                    void runMutation(
                      'prepare',
                      (token, key) =>
                        updateConsultationPreparation(
                          token,
                          caseId,
                          doctorView.summary.id,
                          {
                            expectedRevision: doctorView.revision,
                            confirmedReportId: selectedConfirmedId,
                            meetingKey: meetingKeyInput.trim() || null,
                          },
                          { idempotencyKey: key, userActivity: true },
                        ),
                      'Đã cập nhật chuẩn bị phiên hội chẩn.',
                    )
                  }
                >
                  Lưu chuẩn bị phiên
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  disabled={busyAction !== null || !doctorView.meeting.linked}
                  onClick={() =>
                    void runMutation(
                      'start',
                      (token, key) =>
                        startConsultation(
                          token,
                          caseId,
                          doctorView.summary.id,
                          { expectedRevision: doctorView.revision },
                          { idempotencyKey: key, userActivity: true },
                        ),
                      'Đã bắt đầu phiên hội chẩn.',
                    )
                  }
                >
                  Bắt đầu hội chẩn
                </Button>
              </div>
            </div>
          )}
        </div>
      </CardBody>
    </Card>
  );

  const pinnedReportCard = pinnedReportDetail && (
    <Card>
      <CardHeader
        title={`Báo cáo đã ghim cho phiên (v${pinnedReportDetail.summary.version})`}
        subtitle="Dữ liệu đối chiếu trong phiên hội chẩn (bất biến sau khi bắt đầu)."
      />
      <CardBody>
        <ul className="tm-consultation-statement-list tm-consultation-statement-list--scroll">
          {pinnedReportDetail.statements.map((stmt) => (
            <li key={stmt.statementId} className="tm-consultation-statement-item">
              <div className="tm-consultation-statement-item__head">
                <span className="tm-mono">{stmt.statementId}</span>
                <Badge variant={stmt.origin === 'AI_GENERATED' ? 'info' : 'primary'}>
                  {stmt.origin}
                </Badge>
              </div>
              <p>{stmt.text}</p>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );

  const outcomeCard = doctorView && (
    <Card>
      <CardHeader
        title="Ghi chú & kết quả hội chẩn"
        subtitle={
          doctorView.summary.state === 'COMPLETED'
            ? 'Phiên đã kết thúc; kết quả hội chẩn được khóa bất biến.'
            : 'Chỉ bác sĩ chủ trì mới được lưu kết quả và hoàn tất phiên.'
        }
      />
      <CardBody>
        {doctorView.summary.state === 'COMPLETED' ? (
          <dl className="tm-dl">
            <dt>Ghi chú hội chẩn</dt>
            <dd>{doctorView.outcome?.notes ?? 'Chưa có dữ liệu'}</dd>
            <dt>Kết quả hội chẩn</dt>
            <dd>{doctorView.outcome?.result ?? 'Chưa có dữ liệu'}</dd>
          </dl>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
            <div>
              <label
                htmlFor={`outcome-notes-${caseId}`}
                className="tm-field-label"
                style={{ display: 'block', marginBottom: '0.25rem' }}
              >
                Ghi chú hội chẩn
              </label>
              <textarea
                id={`outcome-notes-${caseId}`}
                className="tm-textarea"
                rows={6}
                disabled={!doctorView.canManage || doctorView.summary.state !== 'IN_PROGRESS'}
                value={outcomeNotes}
                onChange={(event) => setOutcomeNotes(event.target.value)}
              />
            </div>
            <div>
              <label
                htmlFor={`outcome-result-${caseId}`}
                className="tm-field-label"
                style={{ display: 'block', marginBottom: '0.25rem' }}
              >
                Kết quả hội chẩn (bắt buộc khi kết thúc)
              </label>
              <textarea
                id={`outcome-result-${caseId}`}
                className="tm-textarea"
                rows={4}
                disabled={!doctorView.canManage || doctorView.summary.state !== 'IN_PROGRESS'}
                value={outcomeResult}
                onChange={(event) => setOutcomeResult(event.target.value)}
              />
            </div>
            {doctorView.canManage && doctorView.summary.state === 'IN_PROGRESS' && (
              <div className="tm-report-badges">
                <Button
                  type="button"
                  variant="secondary"
                  disabled={busyAction !== null}
                  onClick={() =>
                    void runMutation(
                      'outcome',
                      (token, key) =>
                        saveConsultationOutcome(
                          token,
                          caseId,
                          doctorView.summary.id,
                          {
                            expectedRevision: doctorView.revision,
                            notes: outcomeNotes.trim() || null,
                            result: outcomeResult.trim() || null,
                          },
                          { idempotencyKey: key, userActivity: true },
                        ),
                      'Đã lưu nháp ghi chú/kết quả hội chẩn.',
                    )
                  }
                >
                  Lưu ghi chú/kết quả
                </Button>
                <Button
                  type="button"
                  variant="primary"
                  disabled={busyAction !== null || !outcomeResult.trim()}
                  onClick={() =>
                    void runMutation(
                      'complete',
                      (token, key) =>
                        completeConsultation(
                          token,
                          caseId,
                          doctorView.summary.id,
                          {
                            expectedRevision: doctorView.revision,
                            notes: outcomeNotes.trim() || null,
                            result: outcomeResult.trim(),
                          },
                          { idempotencyKey: key, userActivity: true },
                        ),
                      'Đã hoàn tất phiên hội chẩn và lưu kết quả.',
                    )
                  }
                >
                  Hoàn tất hội chẩn
                </Button>
              </div>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );

  return (
    <div className="tm-consultation-shell">
      <div className="tm-consultation-stack">
        {actionError && (
          <Alert variant="danger">
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              <span>{actionError}</span>
              {needsHostOAuth && doctorView?.canManage && (
                <div>
                  <Button
                    type="button"
                    size="sm"
                    variant="primary"
                    disabled={busyAction !== null}
                    onClick={() => void handleStartHostOAuth()}
                  >
                    Ủy quyền tài khoản Zoom chủ trì (OAuth)
                  </Button>
                </div>
              )}
            </div>
          </Alert>
        )}

        {actionSuccess && <Alert variant="success">{actionSuccess}</Alert>}

        {isDoctor && !activeUnfinished && (
          <Card>
            <CardHeader
              title="Mở phiên hội chẩn mới"
              subtitle="Mỗi ca bệnh chỉ mở một phiên hội chẩn tại một thời điểm."
            />
            <CardBody>
              {!currentConfirmed ? (
                <EmptyState message="Cần có ít nhất một bản báo cáo bác sĩ xác nhận hiện hành (ở tab Duyệt & Xác nhận) trước khi tạo phiên." />
              ) : (
                <div className="tm-report-badges">
                  <span className="tm-muted">
                    Bản xác nhận hiện hành: <strong>v{currentConfirmed.version}</strong>
                  </span>
                  <Button
                    type="button"
                    variant="primary"
                    disabled={busyAction !== null || currentConfirmed.source.stale}
                    onClick={() =>
                      void runMutation(
                        'create',
                        (token, key) =>
                          createConsultation(
                            token,
                            caseId,
                            { confirmedReportId: currentConfirmed.id },
                            { idempotencyKey: key, userActivity: true },
                          ),
                        'Đã tạo phiên hội chẩn mới ở trạng thái Chuẩn bị.',
                      )
                    }
                  >
                    {busyAction === 'create'
                      ? 'Đang tạo phiên...'
                      : 'Tạo phiên hội chẩn từ bản xác nhận hiện hành'}
                  </Button>
                </div>
              )}
            </CardBody>
          </Card>
        )}

        {!selectedConsultation ? (
          <Card>
            <CardBody>
              <EmptyState message="Chưa có phiên hội chẩn nào cho ca bệnh này." />
            </CardBody>
          </Card>
        ) : !doctorView ? (
          <Card>
            <CardHeader
              title={`Phiên hội chẩn #${selectedConsultation.summary.sequence}`}
              subtitle="Chế độ xem tóm tắt dành cho STAFF (không hiển thị liên kết Zoom hoặc nội dung lâm sàng)."
              actions={
                <Badge variant={STATE_META[selectedConsultation.summary.state].variant}>
                  {STATE_META[selectedConsultation.summary.state].label}
                </Badge>
              }
            />
            <CardBody>
              <dl className="tm-dl">
                <dt>Mã phiên</dt>
                <dd className="tm-mono">{selectedConsultation.summary.id}</dd>
                <dt>Thời điểm tạo</dt>
                <dd>{new Date(selectedConsultation.summary.createdAt).toLocaleString('vi-VN')}</dd>
                <dt>Bắt đầu</dt>
                <dd>
                  {selectedConsultation.summary.startedAt
                    ? new Date(selectedConsultation.summary.startedAt).toLocaleString('vi-VN')
                    : 'Chưa bắt đầu'}
                </dd>
                <dt>Kết thúc</dt>
                <dd>
                  {selectedConsultation.summary.completedAt
                    ? new Date(selectedConsultation.summary.completedAt).toLocaleString('vi-VN')
                    : 'Chưa kết thúc'}
                </dd>
              </dl>
            </CardBody>
          </Card>
        ) : isLiveInProgress ? (
          <>
            {summaryCard}
            <div className="tm-consultation-live-grid">
              <div className="tm-consultation-main">
                {doctorView.canRequestJoin && (
                  <ZoomMeetingPanel
                    caseId={caseId}
                    consultationId={doctorView.summary.id}
                    sessionId={sessionId}
                    active={doctorView.summary.state === 'IN_PROGRESS'}
                    busy={busyAction !== null}
                    canAuthorizeHost={doctorView.canManage}
                    onStartHostOAuth={() => void handleStartHostOAuth()}
                    embeddedConfig={embeddedConfig}
                    linkConfig={linkConfig}
                    onRequestEmbedded={() => handleJoin('EMBEDDED')}
                    onRequestFallbackLink={() => handleJoin('LINK')}
                    loadZoomSdk={loadZoomSdk}
                  />
                )}
              </div>
              <div className="tm-consultation-clinical-col">{outcomeCard}</div>
            </div>
          </>
        ) : (
          <>
            {summaryCard}
            <div className="tm-consultation-prep-grid">
              {pinnedReportCard}
              {outcomeCard}
            </div>
          </>
        )}

        <Card>
          <CardHeader title="Lịch sử phiên hội chẩn" />
          <CardBody>
            {historyItems.length === 0 ? (
              <EmptyState message="Chưa có phiên hội chẩn nào." />
            ) : (
              <ul className="tm-consultation-history-grid">
                {historyItems.map((item) => {
                  const active = selectedConsultation?.summary.id === item.summary.id;
                  const meta = STATE_META[item.summary.state];
                  return (
                    <li key={item.summary.id}>
                      <button
                        type="button"
                        className={`tm-report-history-btn ${active ? 'tm-report-history-btn--active' : ''}`}
                        onClick={() => void loadWorkspace(item.summary.id)}
                      >
                        <div className="tm-report-history-btn__top">
                          <strong>Phiên #{item.summary.sequence}</strong>
                          <Badge variant={meta.variant}>{item.summary.state}</Badge>
                        </div>
                        <div className="tm-muted tm-report-small">
                          {new Date(item.summary.createdAt).toLocaleString('vi-VN')}
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
            {nextBeforeSequence !== null && (
              <div style={{ marginTop: 'var(--space-3)' }}>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={busyAction !== null}
                  onClick={() => void handleLoadMore()}
                >
                  Tải thêm phiên hội chẩn
                </Button>
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      <Drawer
        open={quickReference !== null}
        size="lg"
        title={
          quickReference === 'record'
            ? 'Xem nhanh hồ sơ bệnh án'
            : quickReference === 'xray'
              ? 'Xem nhanh ảnh X-quang & kết quả AI'
              : pinnedReportDetail
                ? `Báo cáo đã ghim cho phiên (v${pinnedReportDetail.summary.version})`
                : 'Báo cáo đã ghim cho phiên'
        }
        subtitle="Đối chiếu trực tiếp mà không làm gián đoạn phiên họp Zoom."
        onClose={() => setQuickRefState((prev) => ({ ...prev, contextKey, mode: null }))}
      >
        {quickReference === 'record' && caseDetail?.document && (
          <div className="tm-consultation-drawer-stack">
            <PdfViewer
              caseId={caseId}
              document={caseDetail.document}
              currentPage={quickPdfPage}
              onPageChange={(page) => setQuickRefState((prev) => ({ ...prev, contextKey, page }))}
              activeCitation={null}
              onCaseLostAccess={onCaseLostAccess}
            />
            <StructuredRecordPanel
              caseId={caseId}
              documentId={caseDetail.document.id}
              activeCitation={null}
              onSelectCitation={(citation) => {
                if (citation) {
                  setQuickRefState((prev) => ({ ...prev, contextKey, page: citation.page }));
                }
              }}
              onCaseLostAccess={onCaseLostAccess}
            />
          </div>
        )}
        {quickReference === 'xray' && (
          <XrayWorkspace caseId={caseId} onCaseLostAccess={onCaseLostAccess} />
        )}
        {quickReference === 'report' && pinnedReportDetail && (
          <ul className="tm-consultation-statement-list">
            {pinnedReportDetail.statements.map((stmt) => (
              <li key={stmt.statementId} className="tm-consultation-statement-item">
                <div className="tm-consultation-statement-item__head">
                  <span className="tm-mono">{stmt.statementId}</span>
                  <Badge variant={stmt.origin === 'AI_GENERATED' ? 'info' : 'primary'}>
                    {stmt.origin}
                  </Badge>
                </div>
                <p>{stmt.text}</p>
              </li>
            ))}
          </ul>
        )}
      </Drawer>
    </div>
  );
}
