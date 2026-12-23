import { ClinicalStatements } from './ClinicalStatements';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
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
import {
  getConfirmedDoctorReport,
  getDoctorReportWorkspace,
  listConfirmedDoctorReports,
  type ConfirmedDetail,
  type ConfirmedSummary,
} from '../consultations/api';
import { ConfirmedReportViewer } from '../consultations/ConfirmedReportViewer';
import { DoctorReportEditor } from '../consultations/DoctorReportEditor';
import {
  exportReportVersion,
  formatReportError,
  generateReport,
  getReportVersion,
  getReportWorkspace,
  listReportHistory,
  type Evidence,
  type ExportFormat,
  type GapReason,
  type ReportDetail,
  type ReportGroup,
  type ReportSummary,
  type SourceState,
  type Workspace,
} from './api';
import { canNavigateEvidence } from './evidence';

export interface ReportNavigationContext {
  reportId: string;
  version: number;
}

export type ReportViewMode = 'ai' | 'confirmed' | 'edit';

export interface ReportWorkspaceProps {
  caseId: string;
  onCaseLostAccess?: () => void;
  onReportContextChange?: () => void;
  onSelectedReportChange?: (detail: ReportDetail | null) => void;
  onDirtyChange?: (dirty: boolean) => void;
  onNavigateCitation?: (
    evidence: Evidence,
    context?: ReportNavigationContext,
  ) => Promise<string | null> | string | null | void;
  onNavigateXray?: (
    evidence: Evidence,
    context?: ReportNavigationContext,
  ) => Promise<string | null> | string | null | void;
}

const SOURCE_STATE_LABELS: Record<SourceState, { label: string; variant: BadgeVariant }> = {
  missing: { label: 'Chưa tải lên', variant: 'neutral' },
  not_processed: { label: 'Chưa xử lý', variant: 'warning' },
  in_progress: { label: 'Đang xử lý', variant: 'info' },
  no_fixture: { label: 'Chưa hỗ trợ Mock AI', variant: 'warning' },
  failed: { label: 'Xử lý lỗi', variant: 'danger' },
  partial: { label: 'Một phần · cần đối chiếu', variant: 'warning' },
  valid: { label: 'Hợp lệ', variant: 'success' },
};

const GAP_REASON_LABELS: Record<GapReason, string> = {
  missing: 'Nguồn chưa được tải lên',
  not_processed: 'Nguồn chưa được xử lý',
  in_progress: 'Nguồn đang xử lý',
  no_fixture: 'Nguồn chưa được Mock AI hỗ trợ',
  failed: 'Xử lý nguồn thất bại',
  not_in_source: 'Không có trong nguồn trích xuất (không mặc định phủ định)',
  unverified: 'Chưa được bác sĩ xác minh',
};

const GROUP_LABELS: { key: ReportGroup; label: string }[] = [
  { key: 'symptoms', label: '1. Triệu chứng' },
  { key: 'medical_history', label: '2. Tiền sử' },
  { key: 'medications', label: '3. Thuốc' },
  { key: 'allergies', label: '4. Dị ứng' },
  { key: 'lab_test_times', label: '5. Thời điểm xét nghiệm' },
  { key: 'xray', label: '6. Kết quả X-quang' },
];

const GROUP_DISPLAY_NAMES: Record<ReportGroup, string> = {
  symptoms: 'Triệu chứng',
  medical_history: 'Tiền sử',
  medications: 'Thuốc',
  allergies: 'Dị ứng',
  lab_test_times: 'Thời điểm xét nghiệm',
  xray: 'Kết quả X-quang',
};

export function ReportWorkspace({
  caseId,
  onCaseLostAccess,
  onReportContextChange,
  onSelectedReportChange,
  onDirtyChange,
  onNavigateCitation,
  onNavigateXray,
}: ReportWorkspaceProps) {
  const { status: authStatus, user, sessionId, authorizedRequest } = useAuth();
  const isDoctor = user?.role === 'DOCTOR';

  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [historyItems, setHistoryItems] = useState<ReportSummary[]>([]);
  const [nextBeforeVersion, setNextBeforeVersion] = useState<number | null>(null);

  const [confirmedDetail, setConfirmedDetail] = useState<ConfirmedDetail | null>(null);
  const [confirmedHistory, setConfirmedHistory] = useState<ConfirmedSummary[]>([]);
  const [confirmedNextBeforeVersion, setConfirmedNextBeforeVersion] = useState<number | null>(null);
  const [viewMode, setViewMode] = useState<ReportViewMode>('ai');
  const [historyDrawerOpen, setHistoryDrawerOpen] = useState(false);

  const [loading, setLoading] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [loadingMoreHistory, setLoadingMoreHistory] = useState(false);
  const [loadingMoreConfirmed, setLoadingMoreConfirmed] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<ExportFormat | null>(null);

  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [navError, setNavError] = useState<string | null>(null);

  const contextKey = `${sessionId ?? 'anon'}:${caseId}`;
  const [trackedContext, setTrackedContext] = useState(contextKey);
  if (trackedContext !== contextKey) {
    setTrackedContext(contextKey);
    setWorkspace(null);
    setDetail(null);
    setHistoryItems([]);
    setNextBeforeVersion(null);
    setConfirmedDetail(null);
    setConfirmedHistory([]);
    setConfirmedNextBeforeVersion(null);
    setViewMode('ai');
    setHistoryDrawerOpen(false);
    setLoading(true);
    setLoadingDetail(false);
    setLoadingMoreHistory(false);
    setLoadingMoreConfirmed(false);
    setGenerating(false);
    setExportingFormat(null);
    setLoadError(null);
    setActionError(null);
    setActionNotice(null);
    setNavError(null);
  }

  const mountedRef = useRef(true);
  const epochRef = useRef(0);
  const historyEpochRef = useRef(0);
  const activeContextRef = useRef(contextKey);
  const abortControllerRef = useRef<AbortController | null>(null);
  const generateInFlightRef = useRef(false);
  const loadMoreInFlightRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortControllerRef.current?.abort();
      onReportContextChange?.();
    };
  }, [onReportContextChange]);

  useEffect(() => {
    activeContextRef.current = contextKey;
    historyEpochRef.current += 1;
    loadMoreInFlightRef.current = false;
    onReportContextChange?.();
  }, [contextKey, onReportContextChange]);

  useEffect(() => {
    onSelectedReportChange?.(detail);
  }, [detail, onSelectedReportChange]);

  const isStaleContext = useCallback((expectedContext: string, expectedEpoch?: number) => {
    if (!mountedRef.current || activeContextRef.current !== expectedContext) {
      return true;
    }
    if (typeof expectedEpoch === 'number' && epochRef.current !== expectedEpoch) {
      return true;
    }
    return false;
  }, []);

  const handleAccessFailure = useCallback(
    (err: unknown): boolean => {
      if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
        if (err.status === 404 || err.code === 'NOT_FOUND') {
          onCaseLostAccess?.();
        }
        return true;
      }
      return false;
    },
    [onCaseLostAccess],
  );

  const loadWorkspaceAndReport = useCallback(
    async (preferredReportId?: string | null, preferredConfirmedId?: string | null) => {
      const epoch = ++epochRef.current;
      const expectedContext = contextKey;
      onReportContextChange?.();
      abortControllerRef.current?.abort();
      const controller = new AbortController();
      abortControllerRef.current = controller;

      setLoading(true);
      setLoadError(null);

      try {
        const [ws, hist, docWs, docHist] = await Promise.all([
          authorizedRequest((token) =>
            getReportWorkspace(token, caseId, { signal: controller.signal }),
          ),
          authorizedRequest((token) =>
            listReportHistory(token, caseId, { signal: controller.signal, limit: 10 }),
          ),
          authorizedRequest((token) =>
            getDoctorReportWorkspace(token, caseId, { signal: controller.signal }),
          ).catch(() => null),
          authorizedRequest((token) =>
            listConfirmedDoctorReports(token, caseId, { signal: controller.signal, limit: 10 }),
          ).catch(() => null),
        ]);
        if (controller.signal.aborted || isStaleContext(expectedContext, epoch)) {
          return;
        }
        setWorkspace(ws);
        historyEpochRef.current += 1;
        loadMoreInFlightRef.current = false;
        setLoadingMoreHistory(false);
        setHistoryItems(hist.items);
        setNextBeforeVersion(hist.nextBeforeVersion);

        if (docHist) {
          setConfirmedHistory(docHist.items);
          setConfirmedNextBeforeVersion(docHist.nextBeforeVersion);
        }

        const targetConfirmedId =
          preferredConfirmedId ?? docWs?.currentConfirmed?.id ?? docHist?.items[0]?.id ?? null;

        let loadedConfirmed: ConfirmedDetail | null = null;
        if (targetConfirmedId && !preferredReportId) {
          loadedConfirmed = await authorizedRequest((token) =>
            getConfirmedDoctorReport(token, caseId, targetConfirmedId, {
              signal: controller.signal,
            }),
          ).catch(() => null);
          if (controller.signal.aborted || isStaleContext(expectedContext, epoch)) {
            return;
          }
          setConfirmedDetail(loadedConfirmed);
        } else if (!targetConfirmedId) {
          setConfirmedDetail(null);
        }

        const targetId =
          preferredReportId ?? loadedConfirmed?.summary.aiReportId ?? ws.current?.id ?? null;
        if (!targetId) {
          setDetail(null);
          setViewMode(loadedConfirmed ? 'confirmed' : 'ai');
          setLoading(false);
          return;
        }

        setLoadingDetail(true);
        const repDetail = await authorizedRequest((token) =>
          getReportVersion(token, caseId, targetId, { signal: controller.signal }),
        );
        if (controller.signal.aborted || isStaleContext(expectedContext, epoch)) {
          return;
        }
        setDetail(repDetail);
        if (!preferredReportId && loadedConfirmed) {
          setViewMode('confirmed');
        } else {
          setViewMode('ai');
        }
      } catch (err: unknown) {
        if (
          controller.signal.aborted ||
          isStaleContext(expectedContext, epoch) ||
          (err instanceof Error && err.name === 'AbortError')
        ) {
          return;
        }
        if (handleAccessFailure(err)) {
          setLoadError(formatReportError(err));
          return;
        }
        setLoadError(formatReportError(err));
      } finally {
        if (!controller.signal.aborted && !isStaleContext(expectedContext, epoch)) {
          setLoading(false);
          setLoadingDetail(false);
        }
      }
    },
    [
      authorizedRequest,
      caseId,
      contextKey,
      handleAccessFailure,
      isStaleContext,
      onReportContextChange,
    ],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    void Promise.resolve().then(() => {
      if (mountedRef.current && activeContextRef.current === contextKey) {
        void loadWorkspaceAndReport();
      }
    });
    return () => {
      abortControllerRef.current?.abort();
    };
  }, [authStatus, contextKey, loadWorkspaceAndReport]);

  const handleSelectVersion = useCallback(
    async (reportId: string) => {
      const epoch = ++epochRef.current;
      const expectedContext = contextKey;
      onReportContextChange?.();
      setActionError(null);
      setActionNotice(null);
      setNavError(null);
      setLoadingDetail(true);
      try {
        const repDetail = await authorizedRequest((token) =>
          getReportVersion(token, caseId, reportId),
        );
        if (isStaleContext(expectedContext, epoch)) {
          return;
        }
        setDetail(repDetail);
        setViewMode('ai');
        setHistoryDrawerOpen(false);
      } catch (err: unknown) {
        if (isStaleContext(expectedContext, epoch)) {
          return;
        }
        handleAccessFailure(err);
        setActionError(formatReportError(err));
      } finally {
        if (!isStaleContext(expectedContext, epoch)) {
          setLoadingDetail(false);
        }
      }
    },
    [
      authorizedRequest,
      caseId,
      contextKey,
      handleAccessFailure,
      isStaleContext,
      onReportContextChange,
    ],
  );

  const handleSelectConfirmed = useCallback(
    async (confirmedId: string) => {
      const epoch = ++epochRef.current;
      const expectedContext = contextKey;
      setActionError(null);
      setActionNotice(null);
      setLoadingDetail(true);
      try {
        const conf = await authorizedRequest((token) =>
          getConfirmedDoctorReport(token, caseId, confirmedId, { userActivity: true }),
        );
        if (isStaleContext(expectedContext, epoch)) {
          return;
        }
        setConfirmedDetail(conf);
        if (conf.summary.aiReportId && detail?.report.id !== conf.summary.aiReportId) {
          const aiVer = await authorizedRequest((token) =>
            getReportVersion(token, caseId, conf.summary.aiReportId),
          ).catch(() => null);
          if (!isStaleContext(expectedContext, epoch) && aiVer) {
            setDetail(aiVer);
          }
        }
        if (!isStaleContext(expectedContext, epoch)) {
          setViewMode('confirmed');
          setHistoryDrawerOpen(false);
        }
      } catch (err: unknown) {
        if (isStaleContext(expectedContext, epoch)) {
          return;
        }
        handleAccessFailure(err);
        setActionError(formatReportError(err));
      } finally {
        if (!isStaleContext(expectedContext, epoch)) {
          setLoadingDetail(false);
        }
      }
    },
    [authorizedRequest, caseId, contextKey, detail, handleAccessFailure, isStaleContext],
  );

  const handleLoadMoreConfirmed = useCallback(async () => {
    if (confirmedNextBeforeVersion === null || loadingMoreConfirmed) {
      return;
    }
    const expectedContext = contextKey;
    setLoadingMoreConfirmed(true);
    try {
      const page = await authorizedRequest((token) =>
        listConfirmedDoctorReports(token, caseId, {
          beforeVersion: confirmedNextBeforeVersion,
          limit: 10,
          userActivity: true,
        }),
      );
      if (isStaleContext(expectedContext)) {
        return;
      }
      setConfirmedHistory((prev) => {
        const existing = new Set(prev.map((item) => item.id));
        return [...prev, ...page.items.filter((item) => !existing.has(item.id))];
      });
      setConfirmedNextBeforeVersion(page.nextBeforeVersion);
    } catch (err: unknown) {
      if (!isStaleContext(expectedContext)) {
        setActionError(formatReportError(err));
      }
    } finally {
      if (!isStaleContext(expectedContext)) {
        setLoadingMoreConfirmed(false);
      }
    }
  }, [
    authorizedRequest,
    caseId,
    confirmedNextBeforeVersion,
    contextKey,
    isStaleContext,
    loadingMoreConfirmed,
  ]);

  const handleStartEdit = async () => {
    setActionError(null);
    setActionNotice(null);
    const latestAiId = workspace?.current?.id;
    if (latestAiId && detail?.report.id !== latestAiId) {
      const repDetail = await authorizedRequest((token) =>
        getReportVersion(token, caseId, latestAiId),
      ).catch(() => null);
      if (repDetail) {
        setDetail(repDetail);
      }
    }
    setViewMode('edit');
  };

  const handleLoadMoreHistory = useCallback(async () => {
    if (nextBeforeVersion === null || loadMoreInFlightRef.current) {
      return;
    }
    const expectedContext = contextKey;
    const expectedHistoryEpoch = historyEpochRef.current;
    const cursor = nextBeforeVersion;
    loadMoreInFlightRef.current = true;
    setLoadingMoreHistory(true);
    try {
      const page = await authorizedRequest((token) =>
        listReportHistory(token, caseId, { beforeVersion: cursor, limit: 10 }),
      );
      if (isStaleContext(expectedContext) || historyEpochRef.current !== expectedHistoryEpoch) {
        return;
      }
      setHistoryItems((prev) => {
        const existing = new Set(prev.map((item) => item.id));
        return [...prev, ...page.items.filter((item) => !existing.has(item.id))];
      });
      setNextBeforeVersion(page.nextBeforeVersion);
    } catch (err: unknown) {
      if (!isStaleContext(expectedContext) && historyEpochRef.current === expectedHistoryEpoch) {
        setActionError(formatReportError(err));
      }
    } finally {
      if (!isStaleContext(expectedContext) && historyEpochRef.current === expectedHistoryEpoch) {
        loadMoreInFlightRef.current = false;
        setLoadingMoreHistory(false);
      }
    }
  }, [authorizedRequest, caseId, contextKey, isStaleContext, nextBeforeVersion]);

  const handleGenerate = useCallback(async () => {
    if (!isDoctor || !workspace?.readiness.canGenerate || generateInFlightRef.current) {
      return;
    }
    const epoch = ++epochRef.current;
    const expectedContext = contextKey;
    onReportContextChange?.();
    generateInFlightRef.current = true;
    setGenerating(true);
    setActionError(null);
    setActionNotice(null);
    setNavError(null);

    try {
      const generated = await authorizedRequest((token) =>
        generateReport(
          token,
          caseId,
          {
            sourceToken: workspace.readiness.sourceToken,
            expectedCurrentReportId: workspace.current?.id ?? null,
          },
          { userActivity: true },
        ),
      );
      if (isStaleContext(expectedContext, epoch)) {
        return;
      }
      setDetail(generated);
      const [ws, hist] = await Promise.all([
        authorizedRequest((token) => getReportWorkspace(token, caseId)),
        authorizedRequest((token) => listReportHistory(token, caseId, { limit: 10 })),
      ]);
      if (isStaleContext(expectedContext, epoch)) {
        return;
      }
      setWorkspace(ws);
      historyEpochRef.current += 1;
      loadMoreInFlightRef.current = false;
      setLoadingMoreHistory(false);
      setHistoryItems(hist.items);
      setNextBeforeVersion(hist.nextBeforeVersion);
      setViewMode('ai');
      setActionNotice(`Đã cập nhật báo cáo sơ bộ phiên bản v${generated.report.version}.`);
    } catch (err: unknown) {
      if (isStaleContext(expectedContext, epoch)) {
        return;
      }
      if (handleAccessFailure(err)) {
        setActionError(formatReportError(err));
        return;
      }

      const shouldReconcile =
        err instanceof ApiClientError &&
        (err.status === 503 ||
          err.status === 409 ||
          err.category === 'timeout' ||
          err.category === 'network');

      if (shouldReconcile) {
        try {
          const [ws, hist] = await Promise.all([
            authorizedRequest((token) => getReportWorkspace(token, caseId)),
            authorizedRequest((token) => listReportHistory(token, caseId, { limit: 10 })),
          ]);
          if (isStaleContext(expectedContext, epoch)) {
            return;
          }
          setWorkspace(ws);
          historyEpochRef.current += 1;
          loadMoreInFlightRef.current = false;
          setLoadingMoreHistory(false);
          setHistoryItems(hist.items);
          setNextBeforeVersion(hist.nextBeforeVersion);
          if (ws.current) {
            const latest = await authorizedRequest((token) =>
              getReportVersion(token, caseId, ws.current!.id),
            );
            if (!isStaleContext(expectedContext, epoch)) {
              setDetail(latest);
            }
          }
          if (!isStaleContext(expectedContext, epoch)) {
            if (err.status === 409) {
              setActionError(formatReportError(err));
            } else {
              setActionNotice(
                'Không nhận được xác nhận trực tiếp lúc tạo báo cáo; trạng thái hiện hành đã được đồng bộ lại từ máy chủ.',
              );
            }
          }
          return;
        } catch {
          // Fall through to show original error message.
        }
      }
      setActionError(formatReportError(err));
    } finally {
      generateInFlightRef.current = false;
      if (!isStaleContext(expectedContext, epoch)) {
        setGenerating(false);
      }
    }
  }, [
    authorizedRequest,
    caseId,
    contextKey,
    handleAccessFailure,
    isDoctor,
    isStaleContext,
    onReportContextChange,
    workspace,
  ]);

  const handleExport = useCallback(
    async (format: ExportFormat) => {
      if (!isDoctor || !detail || exportingFormat !== null) {
        return;
      }
      const expectedContext = contextKey;
      const targetReportId = detail.report.id;
      setExportingFormat(format);
      setActionError(null);
      setActionNotice(null);

      let objectUrl: string | null = null;
      try {
        const download = await authorizedRequest((token) =>
          exportReportVersion(token, caseId, targetReportId, format, { userActivity: true }),
        );
        if (isStaleContext(expectedContext)) {
          return;
        }
        objectUrl = URL.createObjectURL(download.blob);
        const anchor = document.createElement('a');
        anchor.href = objectUrl;
        anchor.download = download.filename;
        anchor.rel = 'noopener';
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
      } catch (err: unknown) {
        if (isStaleContext(expectedContext)) {
          return;
        }
        if (err instanceof ApiClientError && err.code === 'REPORT_EXPORT_CHANGED') {
          void loadWorkspaceAndReport(targetReportId);
        } else {
          handleAccessFailure(err);
        }
        setActionError(formatReportError(err));
      } finally {
        if (objectUrl) {
          URL.revokeObjectURL(objectUrl);
        }
        if (!isStaleContext(expectedContext)) {
          setExportingFormat(null);
        }
      }
    },
    [
      authorizedRequest,
      caseId,
      contextKey,
      detail,
      exportingFormat,
      handleAccessFailure,
      isDoctor,
      isStaleContext,
      loadWorkspaceAndReport,
    ],
  );

  const handleEvidenceClick = useCallback(
    async (ev: Evidence) => {
      if (!canNavigateEvidence(ev) || !detail) {
        return;
      }
      const expectedContext = contextKey;
      const expectedEpoch = epochRef.current;
      const navContext: ReportNavigationContext = {
        reportId: detail.report.id,
        version: detail.report.version,
      };
      setNavError(null);
      const errMessage =
        ev.kind === 'citation'
          ? await onNavigateCitation?.(ev, navContext)
          : await onNavigateXray?.(ev, navContext);
      if (isStaleContext(expectedContext, expectedEpoch)) {
        return;
      }
      if (typeof errMessage === 'string' && errMessage.length > 0) {
        setNavError(errMessage);
      }
    },
    [contextKey, detail, isStaleContext, onNavigateCitation, onNavigateXray],
  );

  const groupedStatements = useMemo(() => {
    const map = new Map<ReportGroup, NonNullable<ReportDetail['report']['statements']>>();
    for (const { key } of GROUP_LABELS) {
      map.set(key, []);
    }
    if (detail) {
      for (const stmt of detail.report.statements) {
        map.get(stmt.group)?.push(stmt);
      }
    }
    return map;
  }, [detail]);

  const gapByGroup = useMemo(() => {
    const map = new Map<ReportGroup, GapReason>();
    if (detail) {
      for (const gap of detail.report.gaps) {
        map.set(gap.group, gap.reason);
      }
    }
    return map;
  }, [detail]);

  if (loading && !workspace) {
    return (
      <Card>
        <CardBody>
          <LoadingState message="Đang tải không gian báo cáo hội chẩn..." />
        </CardBody>
      </Card>
    );
  }

  if (loadError && !workspace) {
    return (
      <Card>
        <CardBody>
          <ErrorState message={loadError} onRetry={() => void loadWorkspaceAndReport()} />
        </CardBody>
      </Card>
    );
  }

  if (!workspace) {
    return null;
  }

  const medMeta = SOURCE_STATE_LABELS[workspace.readiness.medicalRecord];
  const xrayMeta = SOURCE_STATE_LABELS[workspace.readiness.xray];
  const canGenerate = isDoctor && workspace.readiness.canGenerate && !generating;

  return (
    <div className="tm-stack" data-testid="report-workspace">
      {viewMode !== 'edit' && (
        <Card>
          <CardHeader
            title="Sẵn sàng nguồn dữ liệu & Tạo báo cáo sơ bộ"
            subtitle={`Nguồn dữ liệu đầu vào cho báo cáo AI`}
            actions={
              <div className="tm-report-toolbar-actions">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() =>
                    void loadWorkspaceAndReport(
                      viewMode === 'ai' ? (detail?.report.id ?? null) : null,
                    )
                  }
                  disabled={loading || generating}
                  data-testid="report-refresh-btn"
                >
                  Tải lại trạng thái
                </Button>
                {isDoctor ? (
                  <Button
                    variant={workspace.current ? 'secondary' : 'primary'}
                    size="sm"
                    onClick={() => void handleGenerate()}
                    disabled={!canGenerate}
                    data-testid="report-generate-btn"
                  >
                    {generating
                      ? 'Đang tạo báo cáo...'
                      : workspace.current
                        ? 'Tạo lại báo cáo AI'
                        : 'Tạo báo cáo sơ bộ'}
                  </Button>
                ) : null}
              </div>
            }
          />
          <CardBody>
            <div className="tm-report-readiness-grid">
              <div className="tm-report-readiness-card" data-testid="readiness-medical-card">
                <div className="tm-report-readiness-card__head">
                  <strong>Hồ sơ bệnh án (PDF)</strong>
                  <Badge variant={medMeta.variant}>{medMeta.label}</Badge>
                </div>
              </div>
              <div className="tm-report-readiness-card" data-testid="readiness-xray-card">
                <div className="tm-report-readiness-card__head">
                  <strong>Ảnh X-quang ngực thẳng</strong>
                  <Badge variant={xrayMeta.variant}>{xrayMeta.label}</Badge>
                </div>
              </div>
            </div>

            {!workspace.readiness.canGenerate ? (
              <div style={{ marginTop: '0.75rem' }}>
                <Alert variant="warning">
                  Cần ít nhất một nguồn hợp lệ (hồ sơ PDF đã trích xuất hoặc ảnh X-quang đã phân
                  tích) mới có thể tạo báo cáo sơ bộ.
                </Alert>
              </div>
            ) : null}

            {!isDoctor ? (
              <div style={{ marginTop: '0.75rem' }}>
                <Alert variant="info">
                  Tài khoản nhân viên hỗ trợ (STAFF) chỉ có quyền xem báo cáo, lịch sử phiên bản và
                  bằng chứng trong ca; thao tác tạo, chỉnh sửa và xuất tệp chỉ dành cho bác sĩ.
                </Alert>
              </div>
            ) : null}
          </CardBody>
        </Card>
      )}

      {loadError ? <Alert variant="danger">{loadError}</Alert> : null}
      {actionError ? <Alert variant="danger">{actionError}</Alert> : null}
      {actionNotice ? <Alert variant="info">{actionNotice}</Alert> : null}
      {navError ? <Alert variant="warning">{navError}</Alert> : null}

      {viewMode === 'edit' ? (
        <DoctorReportEditor
          caseId={caseId}
          selectedAiReport={detail}
          hideConfirmedSection
          onDirtyChange={onDirtyChange}
          onCaseLostAccess={onCaseLostAccess}
          onCancelEdit={() => {
            onDirtyChange?.(false);
            setViewMode(confirmedDetail ? 'confirmed' : 'ai');
          }}
          onConfirmedDetail={(confirmed) => {
            onDirtyChange?.(false);
            setConfirmedDetail(confirmed);
            setConfirmedHistory((prev) => [
              confirmed.summary,
              ...prev
                .filter((item) => item.id !== confirmed.summary.id)
                .map((item) => ({ ...item, isCurrent: false })),
            ]);
            setViewMode('confirmed');
            setActionNotice(`Đã xác nhận báo cáo v${confirmed.summary.version}.`);
          }}
        />
      ) : viewMode === 'confirmed' && confirmedDetail ? (
        <ConfirmedReportViewer
          caseId={caseId}
          detail={confirmedDetail}
          canExport={isDoctor}
          aiReport={detail}
          onCaseLostAccess={onCaseLostAccess}
          onReloadRequested={() => void loadWorkspaceAndReport(null, confirmedDetail.summary.id)}
          headerActions={
            <>
              {isDoctor && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => void handleStartEdit()}
                  data-testid="report-edit-btn"
                >
                  Chỉnh sửa báo cáo
                </Button>
              )}
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => setHistoryDrawerOpen(true)}
                data-testid="report-open-history-btn"
              >
                Lịch sử phiên bản
              </Button>
            </>
          }
        />
      ) : (
        <div className="tm-report-layout">
          <div className="tm-report-main">
            {loadingDetail ? (
              <Card>
                <CardBody>
                  <LoadingState message="Đang tải nội dung phiên bản báo cáo..." />
                </CardBody>
              </Card>
            ) : !detail ? (
              <Card>
                <CardBody>
                  <EmptyState message="Chưa có báo cáo sơ bộ nào cho ca bệnh này. Nhấn nút Tạo báo cáo sơ bộ khi ít nhất một nguồn đã sẵn sàng." />
                </CardBody>
              </Card>
            ) : (
              <Card data-testid="report-document-card">
                <CardHeader
                  title={`BÁO CÁO HỘI CHẨN · v${detail.report.version}`}
                  subtitle={`Tạo lúc ${new Date(detail.report.createdAt).toLocaleString('vi-VN')}`}
                  actions={
                    <div className="tm-report-toolbar-actions">
                      {isDoctor && (
                        <>
                          <Button
                            variant="primary"
                            size="sm"
                            onClick={() => void handleStartEdit()}
                            data-testid="report-edit-btn"
                          >
                            Chỉnh sửa báo cáo
                          </Button>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => void handleExport('pdf')}
                            disabled={exportingFormat !== null}
                            data-testid="report-export-pdf-btn"
                          >
                            {exportingFormat === 'pdf' ? 'Đang xuất PDF...' : 'Xuất PDF'}
                          </Button>
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => void handleExport('json')}
                            disabled={exportingFormat !== null}
                            data-testid="report-export-json-btn"
                          >
                            {exportingFormat === 'json' ? 'Đang xuất JSON...' : 'Xuất JSON'}
                          </Button>
                        </>
                      )}
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => setHistoryDrawerOpen(true)}
                        data-testid="report-open-history-btn"
                      >
                        Lịch sử phiên bản
                      </Button>
                    </div>
                  }
                />
                <CardBody>
                  <div className="tm-report-badges">
                    <Badge variant="warning">Bản AI sơ bộ</Badge>
                    <Badge variant={detail.isCurrent ? 'primary' : 'neutral'}>
                      {detail.isCurrent ? 'Bản hiện hành' : 'Phiên bản lịch sử'}
                    </Badge>
                    {detail.stale ? (
                      <Badge variant="warning" data-testid="report-stale-warning">
                        Nguồn đã thay đổi
                      </Badge>
                    ) : null}
                    {detail.generatorChanged ? (
                      <Badge variant="info">Bộ tạo báo cáo đã nâng cấp</Badge>
                    ) : null}
                  </div>

                  <div style={{ marginTop: '0.75rem' }}>
                    <Alert variant="warning">{detail.report.warning}</Alert>
                  </div>

                  {detail.stale ? (
                    <div style={{ marginTop: '0.75rem' }}>
                      <Alert variant="warning">
                        Nguồn dữ liệu hiện tại của ca bệnh đã thay đổi so với phiên bản báo cáo này.
                        Nội dung lịch sử vẫn được giữ nguyên; bác sĩ có thể chủ động tạo lại bản mới
                        nếu cần.
                      </Alert>
                    </div>
                  ) : null}

                  <section className="tm-report-section">
                    <h3>Nội dung tổng hợp theo nhóm</h3>
                    <div className="tm-report-groups">
                      {GROUP_LABELS.map(({ key, label }) => {
                        const prefix = label.replace(/^\d+\.\s*/, '') + ':';
                        const stmts = groupedStatements.get(key) ?? [];
                        const gapReason = gapByGroup.get(key);
                        return (
                          <div key={key} className="tm-report-group-block">
                            <h4>{label}</h4>
                            {stmts.length > 0 ? (
                              <ClinicalStatements
                                title={label}
                                prefix={prefix}
                                statements={stmts}
                                rows={detail.clinicalRows}
                              />
                            ) : gapReason ? (
                              <p className="tm-text-muted tm-report-small">
                                Chưa có nhận định: {GAP_REASON_LABELS[gapReason]}
                              </p>
                            ) : (
                              <p className="tm-text-muted tm-report-small">Không có dữ kiện.</p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </section>

                  <section className="tm-report-section">
                    <h3>7. Những vấn đề cần kiểm tra</h3>
                    {detail.report.gaps.length === 0 && detail.report.checklist.length === 0 ? (
                      <p className="tm-text-muted tm-report-small">
                        Không có vấn đề cần kiểm tra thêm.
                      </p>
                    ) : (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                        {detail.report.gaps.length > 0 && (
                          <ul className="tm-report-list">
                            {detail.report.gaps.map((gap, index) => (
                              <li key={`${gap.group}-${index}`}>
                                <strong>{GROUP_DISPLAY_NAMES[gap.group]}:</strong>{' '}
                                {GAP_REASON_LABELS[gap.reason]}
                              </li>
                            ))}
                          </ul>
                        )}
                        {detail.report.checklist.length > 0 && (
                          <ul className="tm-report-checklist" data-testid="report-checklist">
                            {detail.report.checklist.map((item) => (
                              <li key={item.id} className="tm-report-checklist-item">
                                <Badge
                                  variant={item.reason === 'unverified' ? 'warning' : 'neutral'}
                                >
                                  {GAP_REASON_LABELS[item.reason]}
                                </Badge>
                                <span>{item.text}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    )}
                  </section>
                </CardBody>
              </Card>
            )}
          </div>

          <aside className="tm-report-aside">
            <Card>
              <CardHeader title="Lịch sử phiên bản" />
              <CardBody>
                {historyItems.length === 0 ? (
                  <p className="tm-text-muted tm-report-small">Chưa có phiên bản đã lưu.</p>
                ) : (
                  <div className="tm-stack">
                    <ul className="tm-report-history-list" data-testid="report-history-list">
                      {historyItems.map((item) => {
                        const isSelected = detail?.report.id === item.id;
                        return (
                          <li key={item.id}>
                            <button
                              type="button"
                              className={`tm-report-history-btn ${
                                isSelected ? 'tm-report-history-btn--active' : ''
                              }`}
                              onClick={() => void handleSelectVersion(item.id)}
                              data-testid={`report-history-item-${item.id}`}
                            >
                              <div className="tm-report-history-btn__top">
                                <strong>Bản AI v{item.version}</strong>
                                <div className="tm-report-badges">
                                  {item.isCurrent ? (
                                    <Badge variant="primary">Hiện hành</Badge>
                                  ) : null}
                                  {item.stale ? (
                                    <Badge variant="warning">Nguồn thay đổi</Badge>
                                  ) : null}
                                </div>
                              </div>
                              <span className="tm-text-muted tm-report-small">
                                {new Date(item.createdAt).toLocaleString('vi-VN')}
                              </span>
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                    {nextBeforeVersion !== null ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => void handleLoadMoreHistory()}
                        disabled={loadingMoreHistory}
                        data-testid="report-history-more-btn"
                      >
                        {loadingMoreHistory ? 'Đang tải...' : 'Tải thêm lịch sử'}
                      </Button>
                    ) : null}
                  </div>
                )}
              </CardBody>
            </Card>
            {detail && detail.report.evidence.length > 0 && (
              <details key={detail.report.id} className="tm-report-sources">
                <summary style={{ cursor: 'pointer' }}>Đối chiếu nguồn của phiên bản này</summary>
                <ul className="tm-report-evidence-list">
                  {detail.report.evidence.map((ev) => {
                    const navigable = canNavigateEvidence(ev);
                    return (
                      <li key={ev.id} className="tm-report-evidence-item">
                        <div className="tm-report-evidence-item__head">
                          <div>
                            <Badge
                              variant={ev.availability === 'available' ? 'success' : 'neutral'}
                            >
                              {ev.availability === 'available' ? 'Khả dụng' : 'Không khả dụng'}
                            </Badge>
                          </div>
                          <Button
                            variant="secondary"
                            size="sm"
                            disabled={!navigable}
                            onClick={() => void handleEvidenceClick(ev)}
                            data-testid={`report-nav-${ev.id}`}
                          >
                            {ev.kind === 'citation' ? 'Mở trích dẫn PDF' : 'Mở ảnh X-quang / ROI'}
                          </Button>
                        </div>
                        {ev.kind === 'citation' && ev.citation ? (
                          <p className="tm-text-muted tm-report-small">
                            Trang {ev.citation.page}
                            {ev.citation.sourceType === 'ocr' ? ' · Nguồn OCR' : ''} · “
                            {ev.citation.sourceText}”
                          </p>
                        ) : null}
                        {ev.kind === 'xray' && ev.xray ? (
                          <p className="tm-text-muted tm-report-small">
                            Nhãn {ev.xray.label} · Điểm Mock: {ev.xray.score} ·{' '}
                            {ev.xray.rois.length > 0
                              ? `${ev.xray.rois.length} vùng quan tâm (ROI)`
                              : 'Không có ROI'}
                          </p>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              </details>
            )}
          </aside>
        </div>
      )}

      <Drawer
        open={historyDrawerOpen}
        title="Lịch sử phiên bản báo cáo"
        subtitle="Chọn bản bác sĩ đã xác nhận hoặc bản AI sơ bộ để xem lại."
        onClose={() => setHistoryDrawerOpen(false)}
      >
        <div className="tm-stack">
          <div>
            <h4 style={{ marginBottom: '0.5rem' }}>Bản bác sĩ đã xác nhận</h4>
            {confirmedHistory.length === 0 ? (
              <p className="tm-text-muted tm-report-small">Chưa có phiên bản xác nhận nào.</p>
            ) : (
              <div className="tm-stack">
                <ul className="tm-report-history-list">
                  {confirmedHistory.map((item) => {
                    const active =
                      viewMode === 'confirmed' && confirmedDetail?.summary.id === item.id;
                    return (
                      <li key={item.id}>
                        <button
                          type="button"
                          className={`tm-report-history-btn ${
                            active ? 'tm-report-history-btn--active' : ''
                          }`}
                          onClick={() => void handleSelectConfirmed(item.id)}
                        >
                          <div className="tm-report-history-btn__top">
                            <strong>Bản xác nhận v{item.version}</strong>
                            <div className="tm-report-badges">
                              {item.isCurrent ? <Badge variant="success">Hiện hành</Badge> : null}
                              {item.source.stale ? (
                                <Badge variant="warning">Nguồn thay đổi</Badge>
                              ) : null}
                            </div>
                          </div>
                          <span className="tm-text-muted tm-report-small">
                            {new Date(item.confirmedAt).toLocaleString('vi-VN')}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
                {confirmedNextBeforeVersion !== null ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void handleLoadMoreConfirmed()}
                    disabled={loadingMoreConfirmed}
                  >
                    {loadingMoreConfirmed ? 'Đang tải...' : 'Tải thêm bản xác nhận'}
                  </Button>
                ) : null}
              </div>
            )}
          </div>

          <div>
            <h4 style={{ marginBottom: '0.5rem' }}>Bản AI sơ bộ</h4>
            {historyItems.length === 0 ? (
              <p className="tm-text-muted tm-report-small">Chưa có bản AI sơ bộ nào.</p>
            ) : (
              <div className="tm-stack">
                <ul className="tm-report-history-list">
                  {historyItems.map((item) => {
                    const active = viewMode === 'ai' && detail?.report.id === item.id;
                    return (
                      <li key={item.id}>
                        <button
                          type="button"
                          className={`tm-report-history-btn ${
                            active ? 'tm-report-history-btn--active' : ''
                          }`}
                          onClick={() => void handleSelectVersion(item.id)}
                        >
                          <div className="tm-report-history-btn__top">
                            <strong>Bản AI v{item.version}</strong>
                            <div className="tm-report-badges">
                              {item.isCurrent ? <Badge variant="primary">Hiện hành</Badge> : null}
                              {item.stale ? <Badge variant="warning">Nguồn thay đổi</Badge> : null}
                            </div>
                          </div>
                          <span className="tm-text-muted tm-report-small">
                            {new Date(item.createdAt).toLocaleString('vi-VN')}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
                {nextBeforeVersion !== null ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void handleLoadMoreHistory()}
                    disabled={loadingMoreHistory}
                  >
                    {loadingMoreHistory ? 'Đang tải...' : 'Tải thêm bản AI'}
                  </Button>
                ) : null}
              </div>
            )}
          </div>
        </div>
      </Drawer>
    </div>
  );
}
