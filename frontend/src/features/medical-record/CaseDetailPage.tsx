import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router';
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  LoadingState,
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

export function CaseDetailPage() {
  const { caseId } = useParams<{ caseId: string }>();
  const { status: authStatus, authorizedRequest } = useAuth();

  const [caseDetail, setCaseDetail] = useState<CaseDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [accessLost, setAccessLost] = useState(false);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [pageState, setPageState] = useState<{ caseId: string | undefined; page: number }>({
    caseId,
    page: 1,
  });
  const activeCaseIdRef = useRef<string | undefined>(caseId);

  useEffect(() => {
    activeCaseIdRef.current = caseId;
  }, [caseId]);

  const currentPage = pageState.caseId === caseId ? pageState.page : 1;
  const visibleCase =
    authStatus === 'authenticated' && caseDetail?.id === caseId ? caseDetail : null;
  const visibleCitation =
    visibleCase && visibleCase.document && activeCitation?.document_id === visibleCase.document.id
      ? activeCitation
      : null;

  const clearClinicalState = useCallback((sourceCaseId?: string) => {
    const activeCaseId = activeCaseIdRef.current;
    if (sourceCaseId && sourceCaseId !== activeCaseId) {
      return;
    }
    setCaseDetail(null);
    setActiveCitation(null);
    setPageState({ caseId: activeCaseId, page: 1 });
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
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <Card>
        <CardHeader
          title={`Ca bệnh ${visibleCase.id}`}
          subtitle={`Tạo lúc ${new Date(visibleCase.created_at).toLocaleString('vi-VN')}`}
          actions={
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', flexWrap: 'wrap' }}>
              <Badge variant={visibleCase.document ? 'success' : 'neutral'}>
                {visibleCase.document ? 'Đã có hồ sơ PDF' : 'Chưa có PDF'}
              </Badge>
              <Link to="/medical-record/cases">
                <Button variant="secondary" size="sm">
                  Danh sách ca
                </Button>
              </Link>
            </div>
          }
        />
        {!visibleCase.document && (
          <CardBody>
            <EmptyState message="Chưa có hồ sơ PDF. Tải lên 1 tệp PDF (1–2 trang, tối đa 10 MiB) ở khung bên dưới để xem tài liệu và chạy Mock AI." />
          </CardBody>
        )}
      </Card>

      {visibleCase.can_manage_access && (
        <CaseMembers
          key={`members-${visibleCase.id}`}
          caseId={visibleCase.id}
          onCaseLostAccess={handleCaseLostAccess}
        />
      )}

      {!visibleCase.document ? (
        <DocumentUpload
          key={`upload-${visibleCase.id}`}
          caseId={visibleCase.id}
          onUploaded={handleUploaded}
          onRefreshCase={handleRefreshCase}
          onCaseLostAccess={handleCaseLostAccess}
        />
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
  );
}
