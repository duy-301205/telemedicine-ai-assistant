import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useParams } from 'react-router';
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  IconActivity,
  IconClipboard,
  IconInfo,
  IconUsers,
  LoadingState,
  PageHeader,
  Tabs,
  type TabItem,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  formatMedicalRecordError,
  getCase,
  type CaseDetail,
  type Citation,
  type DocumentMetadata,
} from './apiClient';
import { CaseMembers } from './CaseMembers';
import { DocumentUpload } from './DocumentUpload';
import { PdfViewer } from './PdfViewer';
import { StructuredRecordPanel } from './StructuredRecordPanel';
import {
  getReportVersion,
  getReportWorkspace,
  type Evidence,
  type ReportDetail,
} from '../reports/api';
import { resolveCitationNavigation, resolveXrayNavigation } from '../reports/evidence';
import { ReportWorkspace, type ReportNavigationContext } from '../reports/ReportWorkspace';
import { ConsultationWorkspace } from '../consultations/ConsultationWorkspace';
import { DoctorReportEditor } from '../consultations/DoctorReportEditor';
import { getCurrentXrayImage, getXrayAnalysis, type XrayLabel } from '../xray/api';
import { XrayWorkspace } from '../xray/XrayWorkspace';

type CaseWorkspaceTab =
  'record' | 'xray' | 'report' | 'doctor-report' | 'consultation' | 'overview' | 'members';

function formatShortCaseId(id: string): string {
  return id.length <= 14 ? id : `${id.slice(0, 8)}…${id.slice(-4)}`;
}

export function CaseDetailPage() {
  const { caseId } = useParams<{ caseId: string }>();
  const { status: authStatus, sessionId, authorizedRequest } = useAuth();

  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [accessLost, setAccessLost] = useState(false);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [activeXrayEvidence, setActiveXrayEvidence] = useState<{
    caseId: string;
    imageId: string;
    attemptId: string;
    label: XrayLabel;
  } | null>(null);
  const [pageState, setPageState] = useState<{ caseId: string | undefined; page: number }>({
    caseId,
    page: 1,
  });
  const [tabState, setTabState] = useState<{
    caseId: string | undefined;
    tab: CaseWorkspaceTab;
  }>({
    caseId,
    tab: 'record',
  });
  const mountedRef = useRef(true);
  const activeCaseIdRef = useRef<string | undefined>(caseId);
  const activeSessionIdRef = useRef<string | null>(sessionId);
  const navEpochRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      navEpochRef.current += 1;
    };
  }, []);

  useEffect(() => {
    activeCaseIdRef.current = caseId;
    activeSessionIdRef.current = sessionId;
    navEpochRef.current += 1;
  }, [caseId, sessionId]);

  const invalidateReportNavigation = useCallback(() => {
    navEpochRef.current += 1;
  }, []);

  const currentPage = pageState.caseId === caseId ? pageState.page : 1;
  const visibleCase =
    authStatus === 'authenticated' && caseDetail?.id === caseId ? caseDetail : null;
  const visibleCitation =
    visibleCase && visibleCase.document && activeCitation?.document_id === visibleCase.document.id
      ? activeCitation
      : null;

  const visibleXrayEvidence =
    visibleCase && activeXrayEvidence?.caseId === visibleCase.id ? activeXrayEvidence : null;

  const availableTabs = useMemo<readonly TabItem<CaseWorkspaceTab>[]>(() => {
    const base: TabItem<CaseWorkspaceTab>[] = [
      { id: 'record', label: 'Hồ sơ bệnh án', icon: <IconClipboard /> },
      { id: 'xray', label: 'Ảnh X-quang', icon: <IconActivity /> },
      { id: 'report', label: 'Báo cáo hội chẩn', icon: <IconClipboard /> },
      { id: 'doctor-report', label: 'Duyệt & Xác nhận', icon: <IconClipboard /> },
      { id: 'consultation', label: 'Hội chẩn trực tuyến', icon: <IconUsers /> },
      { id: 'overview', label: 'Tổng quan ca', icon: <IconInfo /> },
    ];
    if (visibleCase?.can_manage_access) {
      base.push({ id: 'members', label: 'Thành viên & Quyền', icon: <IconUsers /> });
    }
    return base;
  }, [visibleCase?.can_manage_access]);

  const requestedTab: CaseWorkspaceTab = tabState.caseId === caseId ? tabState.tab : 'record';
  const activeTab: CaseWorkspaceTab = availableTabs.some((t) => t.id === requestedTab)
    ? requestedTab
    : 'record';

  useEffect(() => {
    if (activeTab !== 'report') {
      navEpochRef.current += 1;
    }
  }, [activeTab]);

  const handleTabChange = useCallback(
    (nextTab: CaseWorkspaceTab) => {
      if (nextTab !== 'report') {
        navEpochRef.current += 1;
      }
      setTabState({ caseId, tab: nextTab });
    },
    [caseId],
  );

  const clearClinicalState = useCallback((sourceCaseId?: string) => {
    const activeCaseId = activeCaseIdRef.current;
    if (sourceCaseId && sourceCaseId !== activeCaseId) {
      return;
    }
    setCaseDetail(null);
    setActiveCitation(null);
    setActiveXrayEvidence(null);
    setPageState({ caseId: activeCaseId, page: 1 });
    setTabState({ caseId: activeCaseId, tab: 'record' });
    setAccessLost(true);
  }, []);

  const handleCaseLostAccess = useCallback(() => {
    clearClinicalState(caseId);
  }, [caseId, clearClinicalState]);

  const handlePageChange = useCallback(
    (page: number) => {
      setPageState({ caseId, page });
    },
    [caseId],
  );

  const handleSelectCitation = useCallback(
    (citation: Citation | null) => {
      setActiveCitation(citation);
      if (citation) {
        setPageState({ caseId, page: citation.page });
      }
    },
    [caseId],
  );

  const handleNavigateCitationFromReport = useCallback(
    (evidence: Evidence): string | null => {
      const resolution = resolveCitationNavigation(evidence, visibleCase);
      if (!resolution.ok) {
        return resolution.reason;
      }
      setActiveCitation(resolution.citation);
      setPageState({ caseId, page: resolution.citation.page });
      setTabState({ caseId, tab: 'record' });
      return null;
    },
    [caseId, visibleCase],
  );

  const handleNavigateXrayFromReport = useCallback(
    async (evidence: Evidence, reportContext?: ReportNavigationContext): Promise<string | null> => {
      if (!caseId || !reportContext?.reportId) {
        return 'Không xác định được phiên bản báo cáo để đối chiếu bằng chứng.';
      }
      const expectedCaseId = caseId;
      const expectedSessionId = sessionId;
      const navEpoch = ++navEpochRef.current;
      const isStaleNav = () =>
        !mountedRef.current ||
        activeCaseIdRef.current !== expectedCaseId ||
        activeSessionIdRef.current !== expectedSessionId ||
        navEpochRef.current !== navEpoch;

      try {
        const freshDetail = await authorizedRequest((token) =>
          getReportVersion(token, expectedCaseId, reportContext.reportId),
        );
        if (isStaleNav()) {
          return null;
        }
        if (
          freshDetail.report.id !== reportContext.reportId ||
          freshDetail.report.version !== reportContext.version
        ) {
          return 'Phiên bản báo cáo đã thay đổi; không thể mở bằng chứng cũ.';
        }
        const freshEvidence = freshDetail.report.evidence.find((item) => item.id === evidence.id);
        if (
          !freshEvidence ||
          freshEvidence.kind !== 'xray' ||
          freshEvidence.availability !== 'available' ||
          !freshEvidence.xray ||
          !evidence.xray ||
          freshEvidence.xray.imageId !== evidence.xray.imageId ||
          freshEvidence.xray.attemptId !== evidence.xray.attemptId ||
          freshEvidence.xray.label !== evidence.xray.label
        ) {
          return 'Bằng chứng X-quang của phiên bản báo cáo này không còn khả dụng hoặc nguồn đã thay đổi.';
        }

        const current = await authorizedRequest((token) =>
          getCurrentXrayImage(token, expectedCaseId),
        );
        if (isStaleNav()) {
          return null;
        }
        const analysis = current.image
          ? await authorizedRequest((token) =>
              getXrayAnalysis(token, expectedCaseId, current.image!.imageId),
            )
          : null;
        if (isStaleNav()) {
          return null;
        }
        const resolution = resolveXrayNavigation(freshEvidence, current.image, analysis);
        if (!resolution.ok) {
          return resolution.reason;
        }
        setActiveXrayEvidence({
          caseId: expectedCaseId,
          imageId: resolution.imageId,
          attemptId: resolution.attemptId,
          label: resolution.label,
        });
        setTabState({ caseId: expectedCaseId, tab: 'xray' });
        return null;
      } catch (err: unknown) {
        if (isStaleNav()) {
          return null;
        }
        if (err instanceof ApiClientError && (err.status === 403 || err.status === 404)) {
          handleCaseLostAccess();
        }
        return 'Không thể xác minh ảnh X-quang hiện tại để mở bằng chứng.';
      }
    },
    [authorizedRequest, caseId, handleCaseLostAccess, sessionId],
  );

  const fetchCaseDetail = useCallback(
    async (signal?: AbortSignal, expectedCaseId: string | undefined = caseId) => {
      if (!expectedCaseId) {
        setError('Mã ca bệnh không hợp lệ.');
        setLoading(false);
        return;
      }
      if (signal?.aborted || expectedCaseId !== activeCaseIdRef.current) {
        return;
      }
      setLoading(true);
      setError(null);
      setAccessLost(false);
      setActiveCitation(null);
      setPageState({ caseId: expectedCaseId, page: 1 });
      try {
        const detail = await authorizedRequest((token) =>
          getCase(token, expectedCaseId, { signal }),
        );
        if (
          signal?.aborted ||
          expectedCaseId !== activeCaseIdRef.current ||
          detail.id !== expectedCaseId
        ) {
          return;
        }
        setCaseDetail(detail);
      } catch (err: unknown) {
        if (
          signal?.aborted ||
          expectedCaseId !== activeCaseIdRef.current ||
          (err instanceof Error && err.name === 'AbortError')
        ) {
          return;
        }
        if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
          setCaseDetail(null);
          setActiveCitation(null);
          setAccessLost(true);
          setError(formatMedicalRecordError(err));
          return;
        }
        setError(formatMedicalRecordError(err));
      } finally {
        if (!signal?.aborted && expectedCaseId === activeCaseIdRef.current) {
          setLoading(false);
        }
      }
    },
    [authorizedRequest, caseId],
  );

  // Fetch case detail when authenticated or caseId changes.
  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    const controller = new AbortController();
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return fetchCaseDetail(controller.signal, caseId);
      }
      return undefined;
    });
    return () => controller.abort();
  }, [authStatus, caseId, fetchCaseDetail]);

  const handleRefreshCase = useCallback(() => {
    return fetchCaseDetail(undefined, caseId);
  }, [caseId, fetchCaseDetail]);

  const handleUploaded = useCallback((doc: DocumentMetadata) => {
    if (doc.case_id !== activeCaseIdRef.current) {
      return;
    }
    setActiveCitation(null);
    setPageState({ caseId: doc.case_id, page: 1 });
    setCaseDetail((prev) => (prev && prev.id === doc.case_id ? { ...prev, document: doc } : prev));
  }, []);

  if (accessLost) {
    return (
      <Card>
        <CardBody>
          <ErrorState message={error ?? 'Không tìm thấy ca hoặc bạn không có quyền truy cập.'} />
          <div style={{ marginTop: '1rem', textAlign: 'center' }}>
            <Link to="/medical-record/cases">
              <Button variant="secondary">Quay lại danh sách ca</Button>
            </Link>
          </div>
        </CardBody>
      </Card>
    );
  }

  if (loading) {
    return (
      <Card>
        <CardBody>
          <LoadingState message="Đang tải chi tiết ca bệnh..." />
        </CardBody>
      </Card>
    );
  }

  if (error || !visibleCase || !caseId) {
    return (
      <Card>
        <CardBody>
          <ErrorState
            message={error ?? 'Không tìm thấy thông tin ca bệnh.'}
            onRetry={() => void fetchCaseDetail()}
          />
        </CardBody>
      </Card>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      <PageHeader
        title={`Ca bệnh ${visibleCase.case_code ?? formatShortCaseId(visibleCase.id)}`}
        subtitle={`Tạo lúc ${new Date(visibleCase.created_at).toLocaleString('vi-VN')}`}
        badges={
          <>
            <Badge variant={visibleCase.can_manage_access ? 'primary' : 'neutral'}>
              {visibleCase.can_manage_access ? 'Bác sĩ phụ trách' : 'Thành viên được cấp quyền'}
            </Badge>
            <Badge variant={visibleCase.document ? 'success' : 'neutral'}>
              {visibleCase.document ? 'Đã có hồ sơ PDF' : 'Chưa có PDF'}
            </Badge>
          </>
        }
        actions={
          <Link to="/medical-record/cases">
            <Button variant="secondary" size="sm">
              Danh sách ca
            </Button>
          </Link>
        }
      />

      <Tabs
        tabs={availableTabs}
        activeTab={activeTab}
        onChange={handleTabChange}
        ariaLabel="Khu vực làm việc ca bệnh"
      />

      {activeTab === 'record' && (
        <div role="tabpanel" id="tabpanel-record" aria-labelledby="tab-record">
          {!visibleCase.document ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              <Card>
                <CardBody>
                  <EmptyState message="Chưa có hồ sơ PDF. Tải lên 1 tệp PDF (1–2 trang, tối đa 10 MiB) ở khung bên dưới để xem tài liệu và chạy Mock AI." />
                </CardBody>
              </Card>
              <DocumentUpload
                key={`upload-${visibleCase.id}`}
                caseId={visibleCase.id}
                onUploaded={handleUploaded}
                onRefreshCase={handleRefreshCase}
                onCaseLostAccess={handleCaseLostAccess}
              />
            </div>
          ) : (
            <div className="tm-medical-workspace">
              <PdfViewer
                key={`viewer-${visibleCase.document.id}`}
                caseId={visibleCase.id}
                document={visibleCase.document}
                currentPage={currentPage}
                onPageChange={handlePageChange}
                activeCitation={visibleCitation}
                onCaseLostAccess={handleCaseLostAccess}
              />
              <StructuredRecordPanel
                key={`panel-${visibleCase.document.id}`}
                caseId={visibleCase.id}
                documentId={visibleCase.document.id}
                activeCitation={visibleCitation}
                onSelectCitation={handleSelectCitation}
                onCaseLostAccess={handleCaseLostAccess}
              />
            </div>
          )}
        </div>
      )}

      {activeTab === 'xray' && (
        <div role="tabpanel" id="tabpanel-xray" aria-labelledby="tab-xray">
          <XrayWorkspace
            key={`xray-${visibleCase.id}`}
            caseId={visibleCase.id}
            onCaseLostAccess={handleCaseLostAccess}
            requestedEvidence={visibleXrayEvidence}
          />
        </div>
      )}

      {activeTab === 'report' && (
        <div role="tabpanel" id="tabpanel-report" aria-labelledby="tab-report">
          <ReportWorkspace
            key={`report-${visibleCase.id}`}
            caseId={visibleCase.id}
            onCaseLostAccess={handleCaseLostAccess}
            onReportContextChange={invalidateReportNavigation}
            onNavigateCitation={handleNavigateCitationFromReport}
            onNavigateXray={handleNavigateXrayFromReport}
          />
        </div>
      )}

      {activeTab === 'doctor-report' && (
        <div role="tabpanel" id="tabpanel-doctor-report" aria-labelledby="tab-doctor-report">
          <DoctorReportTabPanel
            key={`doctor-report-${visibleCase.id}`}
            caseId={visibleCase.id}
            onCaseLostAccess={handleCaseLostAccess}
          />
        </div>
      )}

      {activeTab === 'consultation' && (
        <div role="tabpanel" id="tabpanel-consultation" aria-labelledby="tab-consultation">
          <ConsultationWorkspace
            key={`consultation-${visibleCase.id}`}
            caseId={visibleCase.id}
            onCaseLostAccess={handleCaseLostAccess}
          />
        </div>
      )}

      {activeTab === 'overview' && (
        <div role="tabpanel" id="tabpanel-overview" aria-labelledby="tab-overview">
          <div className="tm-container-narrow">
            <Card>
              <CardHeader
                title="Thông tin ca bệnh"
                subtitle="Tổng quan định danh và tài liệu đính kèm của ca bệnh."
              />
              <CardBody>
                <dl className="tm-dl">
                  <dt>Mã ca bệnh</dt>
                  <dd className="tm-mono">{visibleCase.case_code ?? visibleCase.id}</dd>

                  <dt>Thời điểm tạo</dt>
                  <dd>{new Date(visibleCase.created_at).toLocaleString('vi-VN')}</dd>

                  <dt>Quyền truy cập hiện hành</dt>
                  <dd>
                    <Badge variant={visibleCase.can_manage_access ? 'primary' : 'neutral'}>
                      {visibleCase.can_manage_access
                        ? 'Bác sĩ phụ trách (Quản lý thành viên)'
                        : 'Thành viên được cấp quyền'}
                    </Badge>
                  </dd>

                  <dt>Hồ sơ PDF</dt>
                  <dd>
                    {visibleCase.document ? (
                      <span>
                        <strong>{visibleCase.document.original_filename}</strong> (
                        {visibleCase.document.page_count} trang ·{' '}
                        {(visibleCase.document.size_bytes / 1024).toFixed(1)} KiB · Tải lên lúc{' '}
                        {new Date(visibleCase.document.uploaded_at).toLocaleString('vi-VN')})
                      </span>
                    ) : (
                      'Chưa có hồ sơ PDF'
                    )}
                  </dd>
                </dl>
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {activeTab === 'members' && visibleCase.can_manage_access && (
        <div role="tabpanel" id="tabpanel-members" aria-labelledby="tab-members">
          <CaseMembers
            key={`members-${visibleCase.id}`}
            caseId={visibleCase.id}
            onCaseLostAccess={handleCaseLostAccess}
          />
        </div>
      )}
    </div>
  );
}

interface DoctorReportTabPanelProps {
  caseId: string;
  onCaseLostAccess: () => void;
}

function DoctorReportTabPanel({ caseId, onCaseLostAccess }: DoctorReportTabPanelProps) {
  const { status: authStatus, authorizedRequest } = useAuth();
  const [aiReport, setAiReport] = useState<ReportDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    const controller = new AbortController();
    void (async () => {
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          setLoadError(null);
          const ws = await authorizedRequest((token) =>
            getReportWorkspace(token, caseId, { signal: controller.signal, userActivity: true }),
          );
          if (!mountedRef.current || controller.signal.aborted) {
            return;
          }
          if (!ws.current) {
            setAiReport(null);
            return;
          }
          const detail = await authorizedRequest((token) =>
            getReportVersion(token, caseId, ws.current!.id, {
              signal: controller.signal,
              userActivity: true,
            }),
          );
          if (!mountedRef.current || controller.signal.aborted) {
            return;
          }
          setAiReport(detail);
          return;
        } catch (err: unknown) {
          if (!mountedRef.current || controller.signal.aborted) {
            return;
          }
          if (err instanceof ApiClientError && err.status === 404) {
            onCaseLostAccess();
            return;
          }
          if (err instanceof ApiClientError && err.status === 503 && attempt === 0) {
            await new Promise((resolve) => setTimeout(resolve, 350));
            if (!mountedRef.current || controller.signal.aborted) {
              return;
            }
            continue;
          }
          setLoadError('Không thể tải báo cáo AI sơ bộ để duyệt. Vui lòng thử lại.');
          return;
        }
      }
    })();
    return () => controller.abort();
  }, [authStatus, authorizedRequest, caseId, onCaseLostAccess, reloadToken]);

  if (loadError) {
    return <ErrorState message={loadError} onRetry={() => setReloadToken((prev) => prev + 1)} />;
  }

  return (
    <DoctorReportEditor
      caseId={caseId}
      selectedAiReport={aiReport}
      onCaseLostAccess={onCaseLostAccess}
    />
  );
}
