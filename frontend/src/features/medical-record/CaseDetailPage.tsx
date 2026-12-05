import { useCallback, useEffect, useState } from 'react';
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

  const currentPage = pageState.caseId === caseId ? pageState.page : 1;
  const visibleCase =
    authStatus === 'authenticated' && caseDetail?.id === caseId ? caseDetail : null;
  const visibleCitation =
    visibleCase && visibleCase.document && activeCitation?.document_id === visibleCase.document.id
      ? activeCitation
      : null;

  const clearClinicalState = useCallback(() => {
    setCaseDetail(null);
    setActiveCitation(null);
    setPageState({ caseId, page: 1 });
    setAccessLost(true);
  }, [caseId]);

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
    async (signal?: AbortSignal) => {
      if (!caseId) {
        setError('Mã ca bệnh không hợp lệ.');
        setLoading(false);
        return;
      }
      setLoading(true);
      setError(null);
      setAccessLost(false);
      setActiveCitation(null);
      setPageState({ caseId, page: 1 });
      try {
        const detail = await authorizedRequest((token) => getCase(token, caseId, { signal }));
        if (!signal?.aborted) {
          setCaseDetail(detail);
        }
      } catch (err: unknown) {
        if (signal?.aborted || (err instanceof Error && err.name === 'AbortError')) {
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
        if (!signal?.aborted) {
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
        return fetchCaseDetail(controller.signal);
      }
      return undefined;
    });
    return () => controller.abort();
  }, [authStatus, caseId, fetchCaseDetail]);

  const handleUploaded = useCallback(
    (doc: DocumentMetadata) => {
      setActiveCitation(null);
      setPageState({ caseId, page: 1 });
      setCaseDetail((prev) => (prev ? { ...prev, document: doc } : prev));
    },
    [caseId],
  );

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
        <CaseMembers caseId={visibleCase.id} onCaseLostAccess={clearClinicalState} />
      )}

      {!visibleCase.document ? (
        <DocumentUpload
          caseId={visibleCase.id}
          onUploaded={handleUploaded}
          onRefreshCase={() => fetchCaseDetail()}
          onCaseLostAccess={clearClinicalState}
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
            onCaseLostAccess={clearClinicalState}
          />
          <StructuredRecordPanel
            key={`panel-${visibleCase.document.id}`}
            caseId={visibleCase.id}
            documentId={visibleCase.document.id}
            activeCitation={visibleCitation}
            onSelectCitation={handleSelectCitation}
            onCaseLostAccess={clearClinicalState}
          />
        </div>
      )}
    </div>
  );
}
