import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorState,
  LoadingState,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  EXTRACTION_GROUP_ORDER,
  formatMedicalRecordError,
  getCitationSourceType,
  getExtraction,
  getItemCitations,
  isValidCitation,
  processExtraction,
  type Citation,
  type ExtractionGroupKey,
  type ExtractionGroupStatus,
  type ExtractionGroups,
  type ExtractionState,
} from './apiClient';

interface StructuredRecordPanelProps {
  caseId: string;
  documentId: string;
  activeCitation: Citation | null;
  onSelectCitation: (citation: Citation | null) => void;
  onCaseLostAccess?: () => void;
}

const EMPTY_GROUPS: ExtractionGroups = {
  symptoms: [],
  medical_history: [],
  medications: [],
  allergies: [],
  test_times: [],
};

const NON_RETRYABLE_ATTEMPT_ERRORS = new Set([
  'INVALID_EXTRACTION',
  'EXTRACTION_CONFIG',
  'EXTRACTION_QUOTA',
  'UNSUPPORTED_DOCUMENT',
  'UNVERIFIED_SOURCE',
  'EXTRACTION_NOT_ALLOWED',
]);

function isSameCitation(a: Citation | null, b: Citation): boolean {
  if (!a) {
    return false;
  }
  return (
    a.document_id === b.document_id &&
    a.page === b.page &&
    a.source_text === b.source_text &&
    a.rect.left === b.rect.left &&
    a.rect.top === b.rect.top &&
    a.rect.right === b.rect.right &&
    a.rect.bottom === b.rect.bottom
  );
}

function formatFailedCode(code: string, source: 'mock' | 'gemini' = 'mock'): string {
  const providerLabel = source === 'gemini' ? 'Gemini AI' : 'Mock AI';
  switch (code) {
    case 'EXTRACTION_UNAVAILABLE':
      return `Dịch vụ trích xuất ${providerLabel} tạm thời gián đoạn. Vui lòng thử xử lý lại.`;
    case 'STORAGE_UNAVAILABLE':
      return 'Kho lưu trữ PDF tạm thời không đọc được để trích xuất. Vui lòng thử lại.';
    case 'INVALID_EXTRACTION':
      return 'Kết quả trích xuất không hợp lệ hoặc sai nguồn trích dẫn. Không công bố kết quả này.';
    case 'EXTRACTION_NOT_ALLOWED':
      return 'Tài liệu PDF này chưa nằm trong danh sách hồ sơ tổng hợp được phép gửi sang Gemini AI.';
    case 'EXTRACTION_BUSY':
      return 'Hệ thống đang xử lý một yêu cầu trích xuất AI khác. Vui lòng chờ giây lát rồi thử lại.';
    case 'EXTRACTION_STALE':
      return 'Dữ liệu hồ sơ hoặc cấu hình trích xuất đã thay đổi trong lúc xử lý. Vui lòng thử lại.';
    case 'UNSUPPORTED_DOCUMENT':
      return 'Không thể phân tích đầy đủ PDF do bố cục, nội dung khó đọc hoặc giới hạn xử lý. Vui lòng xem lại tài liệu gốc.';
    case 'EXTRACTION_TIMEOUT':
      return 'Yêu cầu trích xuất AI quá thời gian chờ. Vui lòng thử lại.';
    case 'EXTRACTION_CONFIG':
      return 'Cấu hình dịch vụ trích xuất AI chưa hợp lệ hoặc chưa sẵn sàng.';
    case 'EXTRACTION_QUOTA':
      return 'Dịch vụ trích xuất AI tạm thời vượt hạn mức sử dụng. Vui lòng thử lại sau.';
    case 'UNVERIFIED_SOURCE':
      return 'Kết quả trích xuất không thể đối chiếu nguồn trích dẫn hợp lệ trên tài liệu PDF.';
    default:
      return `Không thể xử lý trích xuất ${providerLabel}.`;
  }
}

function getProviderLabel(source: 'mock' | 'gemini', model?: string | null): string {
  if (source === 'gemini') {
    return model ? `Gemini AI · ${model}` : 'Gemini AI';
  }
  return 'Mock AI';
}

interface ExtractionGroupListProps {
  groups: ExtractionGroups;
  groupStatus?: Record<ExtractionGroupKey, ExtractionGroupStatus>;
  documentId: string;
  activeCitation: Citation | null;
  onSelectCitation: (citation: Citation | null) => void;
  testIdPrefix?: string;
}

function ExtractionGroupList({
  groups,
  groupStatus,
  documentId,
  activeCitation,
  onSelectCitation,
  testIdPrefix = 'extraction',
}: ExtractionGroupListProps) {
  return (
    <div className="tm-extraction-groups">
      {EXTRACTION_GROUP_ORDER.map(({ key, label }) => {
        const items = groups[key] ?? [];
        const status: ExtractionGroupStatus =
          groupStatus?.[key] ?? (items.length > 0 ? 'documented' : 'not_mentioned');

        return (
          <section
            key={key}
            className="tm-extraction-group"
            aria-label={label}
            data-testid={`${testIdPrefix}-group-${key}`}
          >
            <h3 className="tm-extraction-group__title">{label}</h3>
            {status === 'unverified' ? (
              <p className="tm-text-muted" style={{ margin: 0, fontSize: 'var(--text-sm)' }}>
                Chưa xác minh được thông tin
              </p>
            ) : status === 'not_mentioned' || items.length === 0 ? (
              <p className="tm-text-muted" style={{ margin: 0, fontSize: 'var(--text-sm)' }}>
                Chưa có dữ liệu
              </p>
            ) : (
              <ul className="tm-extraction-list">
                {items.map((item, idx) => {
                  const citations = getItemCitations(item);
                  const matchedCitation = citations.find((cit) =>
                    isSameCitation(activeCitation, cit),
                  );
                  const displayCitation = matchedCitation ?? citations[0];
                  const active = Boolean(matchedCitation);
                  const hasMultipleCitations = citations.length > 1;

                  return (
                    <li
                      key={`${key}-${idx}`}
                      className={`tm-extraction-item ${active ? 'tm-extraction-item--active' : ''}`}
                    >
                      <span style={{ fontWeight: 600, fontSize: 'var(--text-sm)' }}>
                        {item.value}
                      </span>
                      <span className="tm-text-muted" style={{ fontSize: 'var(--text-xs)' }}>
                        Nguồn: “{displayCitation.source_text}”
                        {getCitationSourceType(displayCitation) === 'ocr' && (
                          <span
                            className="tm-citation-source-tag"
                            title="Trích xuất qua OCR từ ảnh scan, cần đối chiếu trực tiếp trên tài liệu gốc"
                          >
                            {' '}
                            (OCR)
                          </span>
                        )}
                      </span>
                      <div className="tm-citation-actions">
                        {citations.map((cit, citIdx) => {
                          const citActive = isSameCitation(activeCitation, cit);
                          const valid = isValidCitation(cit, documentId);
                          const isOcr = getCitationSourceType(cit) === 'ocr';
                          const btnLabel = hasMultipleCitations
                            ? `Nguồn ${citIdx + 1} · Trang ${cit.page}${isOcr ? ' (OCR)' : ''}`
                            : `Trang ${cit.page} — Xem nguồn${isOcr ? ' (OCR)' : ''}`;

                          return (
                            <Button
                              key={`${key}-${idx}-cit-${citIdx}`}
                              type="button"
                              size="sm"
                              variant={citActive ? 'primary' : 'secondary'}
                              className="tm-citation-btn"
                              aria-pressed={citActive}
                              disabled={!valid}
                              title={
                                !valid
                                  ? 'Tọa độ nguồn trích dẫn không hợp lệ'
                                  : isOcr
                                    ? 'Nguồn OCR — bấm để đối chiếu trên tài liệu gốc'
                                    : 'Nguồn văn bản PDF — bấm để xem vị trí trên tài liệu'
                              }
                              onClick={() => onSelectCitation(cit)}
                            >
                              {btnLabel}
                            </Button>
                          );
                        })}
                      </div>
                      {citations.some((cit) => !isValidCitation(cit, documentId)) && (
                        <span
                          className="tm-text-danger"
                          style={{ fontSize: 'var(--text-xs)' }}
                          role="status"
                        >
                          Có vùng nguồn trích dẫn không hợp lệ, không thể định vị trên PDF.
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}

export function StructuredRecordPanel({
  caseId,
  documentId,
  activeCitation,
  onSelectCitation,
  onCaseLostAccess,
}: StructuredRecordPanelProps) {
  const { authorizedRequest } = useAuth();
  const [state, setState] = useState<ExtractionState | null>(null);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState(false);
  const [requestError, setRequestError] = useState<string | null>(null);
  const autoTriggeredForDocRef = useRef<string | null>(null);
  const processingRef = useRef(false);
  const processRequestIdRef = useRef(0);
  const processAbortControllerRef = useRef<AbortController | null>(null);
  const activeContextRef = useRef(`${caseId}:${documentId}`);

  useEffect(() => {
    activeContextRef.current = `${caseId}:${documentId}`;
    return () => {
      processAbortControllerRef.current?.abort();
      processAbortControllerRef.current = null;
      processingRef.current = false;
    };
  }, [caseId, documentId]);

  const runProcess = useCallback(
    async (userActivity: boolean, signal?: AbortSignal) => {
      if (processingRef.current) {
        return;
      }
      const expectedContext = `${caseId}:${documentId}`;
      const requestId = ++processRequestIdRef.current;
      const localController = new AbortController();
      processAbortControllerRef.current?.abort();
      processAbortControllerRef.current = localController;

      const onExternalAbort = () => localController.abort();
      if (signal) {
        if (signal.aborted) {
          localController.abort();
        } else {
          signal.addEventListener('abort', onExternalAbort, { once: true });
        }
      }

      processingRef.current = true;
      setProcessing(true);
      setRequestError(null);
      try {
        const result = await authorizedRequest((token) =>
          processExtraction(token, caseId, documentId, {
            userActivity,
            signal: localController.signal,
          }),
        );
        if (!localController.signal.aborted && activeContextRef.current === expectedContext) {
          setState(result);
        }
      } catch (err: unknown) {
        if (
          localController.signal.aborted ||
          activeContextRef.current !== expectedContext ||
          (err instanceof Error && err.name === 'AbortError')
        ) {
          return;
        }
        if (
          err instanceof ApiClientError &&
          (err.status === 404 || (err.status === 403 && err.code !== 'EXTRACTION_NOT_ALLOWED'))
        ) {
          onCaseLostAccess?.();
          return;
        }
        // Refresh GET state so preserved results and last_attempt metadata stay synchronized.
        try {
          const latest = await authorizedRequest((token) =>
            getExtraction(token, caseId, documentId, {
              userActivity: false,
              signal: localController.signal,
            }),
          );
          if (!localController.signal.aborted && activeContextRef.current === expectedContext) {
            setState(latest);
            if (latest.status !== 'failed') {
              const hasAttemptError =
                latest.last_attempt?.status === 'failed' &&
                latest.last_attempt.error_code ===
                  (err instanceof ApiClientError ? err.code : null);
              if (!hasAttemptError) {
                setRequestError(formatMedicalRecordError(err));
              }
            }
          }
        } catch {
          if (!localController.signal.aborted && activeContextRef.current === expectedContext) {
            onSelectCitation(null);
            setRequestError(formatMedicalRecordError(err));
          }
        }
      } finally {
        signal?.removeEventListener('abort', onExternalAbort);
        if (processRequestIdRef.current === requestId) {
          processingRef.current = false;
          if (processAbortControllerRef.current === localController) {
            processAbortControllerRef.current = null;
          }
        }
        if (!localController.signal.aborted && activeContextRef.current === expectedContext) {
          setProcessing(false);
        }
      }
    },
    [authorizedRequest, caseId, documentId, onCaseLostAccess, onSelectCitation],
  );

  const loadInitial = useCallback(
    async (signal?: AbortSignal) => {
      const expectedContext = `${caseId}:${documentId}`;
      setLoading(true);
      setRequestError(null);
      // CaseDetailPage owns the selection, including navigation from report evidence.
      setState(null);
      try {
        const current = await authorizedRequest((token) =>
          getExtraction(token, caseId, documentId, { userActivity: false, signal }),
        );
        if (signal?.aborted || activeContextRef.current !== expectedContext) {
          return;
        }
        if (current.status === 'not_started' && autoTriggeredForDocRef.current !== documentId) {
          autoTriggeredForDocRef.current = documentId;
          setLoading(false);
          await runProcess(false, signal);
          return;
        }
        setState(current);
      } catch (err: unknown) {
        if (
          signal?.aborted ||
          activeContextRef.current !== expectedContext ||
          (err instanceof Error && err.name === 'AbortError')
        ) {
          return;
        }
        if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
          onCaseLostAccess?.();
          return;
        }
        setRequestError(formatMedicalRecordError(err));
      } finally {
        if (!signal?.aborted && activeContextRef.current === expectedContext) {
          setLoading(false);
        }
      }
    },
    [authorizedRequest, caseId, documentId, onCaseLostAccess, runProcess],
  );

  useEffect(() => {
    const controller = new AbortController();
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadInitial(controller.signal);
      }
      return undefined;
    });
    return () => controller.abort();
  }, [loadInitial]);

  const groupsToRender: ExtractionGroups | null =
    state?.status === 'succeeded'
      ? state.groups
      : state?.status === 'no_fixture'
        ? EMPTY_GROUPS
        : null;

  const activeSource = state?.source ?? 'mock';
  const providerBadge = state ? (
    <Badge variant={activeSource === 'gemini' ? 'info' : 'neutral'}>
      {getProviderLabel(activeSource, state.provenance?.model)}
    </Badge>
  ) : null;

  const hasPreservedLastAttemptError =
    state !== null &&
    (state.status === 'succeeded' || state.status === 'no_fixture') &&
    state.last_attempt?.status === 'failed';

  return (
    <Card>
      <CardHeader
        title="Hồ sơ có cấu trúc (5 nhóm)"
        subtitle="Chỉ hỗ trợ bác sĩ chuẩn bị hội chẩn, không thay thế chẩn đoán lâm sàng."
        actions={providerBadge}
      />
      <CardBody>
        {loading || processing ? (
          <LoadingState
            message={
              processing
                ? `Đang xử lý trích xuất ${activeSource === 'gemini' ? 'Gemini AI' : 'AI'} trên PDF đã lưu...`
                : 'Đang tải kết quả trích xuất...'
            }
          />
        ) : requestError && !state ? (
          <ErrorState message={requestError} onRetry={() => void loadInitial()} />
        ) : state?.status === 'failed' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {requestError && <Alert variant="danger">{requestError}</Alert>}
            <Alert variant={state.error.code === 'UNSUPPORTED_DOCUMENT' ? 'warning' : 'danger'}>
              <strong>
                {state.error.code === 'UNSUPPORTED_DOCUMENT'
                  ? 'Tài liệu chưa được hỗ trợ hoặc không đọc được:'
                  : `Lỗi xử lý ${state.source === 'gemini' ? 'Gemini AI' : 'Mock AI'} (${state.error.code}):`}
              </strong>{' '}
              {formatFailedCode(state.error.code, state.source)}
            </Alert>
            {state.error.retryable && (
              <div>
                <Button type="button" disabled={processing} onClick={() => void runProcess(true)}>
                  Thử xử lý lại
                </Button>
              </div>
            )}
            {state.last_attempt?.partial && (
              <div
                className="tm-partial-section"
                data-testid="partial-extraction-section"
                style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}
              >
                <Alert variant="warning">
                  <strong>Kết quả phân tích một phần (chưa hoàn chỉnh):</strong> Chỉ hiển thị các
                  nhóm đã xác minh được để bác sĩ tham khảo, không được dùng để tạo báo cáo hội
                  chẩn.
                </Alert>
                <ExtractionGroupList
                  groups={state.last_attempt.partial.groups}
                  groupStatus={state.last_attempt.partial.group_status}
                  documentId={documentId}
                  activeCitation={activeCitation}
                  onSelectCitation={onSelectCitation}
                  testIdPrefix="partial"
                />
              </div>
            )}
          </div>
        ) : state?.status === 'not_started' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {requestError && <Alert variant="danger">{requestError}</Alert>}
            <Alert variant="info">
              {state.source === 'gemini'
                ? 'Chưa chạy trích xuất Gemini AI cho tài liệu này.'
                : 'Chưa chạy trích xuất Mock AI cho tài liệu này.'}
            </Alert>
            <div>
              <Button type="button" disabled={processing} onClick={() => void runProcess(true)}>
                {state.source === 'gemini' ? 'Chạy trích xuất AI' : 'Chạy Mock AI'}
              </Button>
            </div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {requestError && <Alert variant="danger">{requestError}</Alert>}

            {state?.configuration_changed && state.configured_source && (
              <Alert variant="warning">
                Cấu hình trích xuất hiện tại ({getProviderLabel(state.configured_source)}) khác với
                nguồn đã tạo kết quả đang lưu ({getProviderLabel(state.source)}). Kết quả cũ vẫn
                được giữ nguyên.{' '}
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={processing}
                  onClick={() => void runProcess(true)}
                >
                  Cập nhật theo cấu hình mới
                </Button>
              </Alert>
            )}

            {state?.stale && !state.configuration_changed && (
              <Alert variant="warning">
                Kết quả trích xuất này đã cũ so với phiên bản pipeline hiện tại.{' '}
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={processing}
                  onClick={() => void runProcess(true)}
                >
                  Trích xuất lại
                </Button>
              </Alert>
            )}

            {hasPreservedLastAttemptError && state?.last_attempt && (
              <Alert variant="warning">
                <strong>
                  Lần xử lý gần nhất thất bại ({state.last_attempt.error_code ?? 'UNKNOWN'}):
                </strong>{' '}
                {formatFailedCode(
                  state.last_attempt.error_code ?? 'EXTRACTION_UNAVAILABLE',
                  state.last_attempt.source,
                )}{' '}
                Kết quả hợp lệ trước đó vẫn được giữ nguyên.{' '}
                {(!state.last_attempt.error_code ||
                  !NON_RETRYABLE_ATTEMPT_ERRORS.has(state.last_attempt.error_code)) && (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={processing}
                    onClick={() => void runProcess(true)}
                  >
                    Thử xử lý lại
                  </Button>
                )}
              </Alert>
            )}

            {state?.status === 'no_fixture' && (
              <Alert variant="warning">Không có dữ liệu Mock AI cho hồ sơ này</Alert>
            )}

            {groupsToRender && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                {hasPreservedLastAttemptError && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <Badge variant="success">Kết quả thành công trước đó đang sử dụng</Badge>
                  </div>
                )}
                <ExtractionGroupList
                  groups={groupsToRender}
                  documentId={documentId}
                  activeCitation={activeCitation}
                  onSelectCitation={onSelectCitation}
                />
              </div>
            )}

            {hasPreservedLastAttemptError && state?.last_attempt?.partial && (
              <div
                className="tm-partial-section"
                data-testid="partial-extraction-section"
                style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}
              >
                <Alert variant="warning">
                  <strong>Kết quả phân tích một phần (lần thử mới nhất — chưa hoàn chỉnh):</strong>{' '}
                  Tách biệt với kết quả thành công trước đó và không được dùng để tạo báo cáo hội
                  chẩn.
                </Alert>
                <ExtractionGroupList
                  groups={state.last_attempt.partial.groups}
                  groupStatus={state.last_attempt.partial.group_status}
                  documentId={documentId}
                  activeCitation={activeCitation}
                  onSelectCitation={onSelectCitation}
                  testIdPrefix="partial"
                />
              </div>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
