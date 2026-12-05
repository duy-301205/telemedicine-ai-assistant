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
  getExtraction,
  processExtraction,
  type Citation,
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

function formatFailedCode(code: string): string {
  switch (code) {
    case 'EXTRACTION_UNAVAILABLE':
      return 'Dịch vụ trích xuất Mock AI tạm thời gián đoạn. Vui lòng thử xử lý lại.';
    case 'STORAGE_UNAVAILABLE':
      return 'Kho lưu trữ PDF tạm thời không đọc được để trích xuất. Vui lòng thử lại.';
    case 'INVALID_EXTRACTION':
      return 'Kết quả trích xuất không hợp lệ hoặc sai nguồn trích dẫn. Không công bố kết quả này.';
    default:
      return 'Không thể xử lý trích xuất Mock AI.';
  }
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

  const runProcess = useCallback(
    async (userActivity: boolean, signal?: AbortSignal) => {
      setProcessing(true);
      setRequestError(null);
      try {
        const result = await authorizedRequest((token) =>
          processExtraction(token, caseId, documentId, { userActivity, signal }),
        );
        if (!signal?.aborted) {
          setState(result);
        }
      } catch (err: unknown) {
        if (signal?.aborted || (err instanceof Error && err.name === 'AbortError')) {
          return;
        }
        if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
          onCaseLostAccess?.();
          return;
        }
        onSelectCitation(null);
        // Refresh GET state so persisted failed status (retryable/non-retryable) is shown accurately.
        try {
          const latest = await authorizedRequest((token) =>
            getExtraction(token, caseId, documentId, { userActivity: false, signal }),
          );
          if (!signal?.aborted) {
            setState(latest);
          }
        } catch {
          if (!signal?.aborted) {
            setRequestError(formatMedicalRecordError(err));
          }
        }
      } finally {
        if (!signal?.aborted) {
          setProcessing(false);
        }
      }
    },
    [authorizedRequest, caseId, documentId, onCaseLostAccess, onSelectCitation],
  );

  const loadInitial = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setRequestError(null);
      setState(null);
      onSelectCitation(null);
      try {
        const current = await authorizedRequest((token) =>
          getExtraction(token, caseId, documentId, { userActivity: false, signal }),
        );
        if (signal?.aborted) {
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
        if (signal?.aborted || (err instanceof Error && err.name === 'AbortError')) {
          return;
        }
        if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
          onCaseLostAccess?.();
          return;
        }
        setRequestError(formatMedicalRecordError(err));
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [authorizedRequest, caseId, documentId, onCaseLostAccess, onSelectCitation, runProcess],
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

  return (
    <Card>
      <CardHeader
        title="Hồ sơ có cấu trúc (5 nhóm)"
        subtitle="Chỉ hỗ trợ bác sĩ chuẩn bị hội chẩn, không thay thế chẩn đoán lâm sàng."
        actions={<Badge variant="info">Mock AI</Badge>}
      />
      <CardBody>
        {loading || processing ? (
          <LoadingState
            message={
              processing
                ? 'Đang xử lý trích xuất Mock AI trên PDF đã lưu...'
                : 'Đang tải kết quả trích xuất...'
            }
          />
        ) : requestError ? (
          <ErrorState message={requestError} onRetry={() => void loadInitial()} />
        ) : state?.status === 'failed' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            <Alert variant="danger">
              <strong>Lỗi xử lý Mock AI ({state.error.code}):</strong>{' '}
              {formatFailedCode(state.error.code)}
            </Alert>
            {state.error.retryable && (
              <div>
                <Button type="button" onClick={() => void runProcess(true)}>
                  Thử xử lý lại
                </Button>
              </div>
            )}
          </div>
        ) : state?.status === 'not_started' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            <Alert variant="info">Chưa chạy trích xuất Mock AI cho tài liệu này.</Alert>
            <div>
              <Button type="button" onClick={() => void runProcess(true)}>
                Chạy Mock AI
              </Button>
            </div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {state?.status === 'no_fixture' && (
              <Alert variant="warning">Không có dữ liệu Mock AI cho hồ sơ này</Alert>
            )}

            {groupsToRender && (
              <div className="tm-extraction-groups">
                {EXTRACTION_GROUP_ORDER.map(({ key, label }) => {
                  const items = groupsToRender[key];
                  return (
                    <section key={key} className="tm-extraction-group" aria-label={label}>
                      <h3 className="tm-extraction-group__title">{label}</h3>
                      {items.length === 0 ? (
                        <p
                          className="tm-text-muted"
                          style={{ margin: 0, fontSize: 'var(--text-sm)' }}
                        >
                          Chưa có dữ liệu
                        </p>
                      ) : (
                        <ul className="tm-extraction-list">
                          {items.map((item, idx) => {
                            const active = isSameCitation(activeCitation, item.citation);
                            return (
                              <li
                                key={`${key}-${idx}`}
                                className={`tm-extraction-item ${active ? 'tm-extraction-item--active' : ''}`}
                              >
                                <span style={{ fontWeight: 600, fontSize: 'var(--text-sm)' }}>
                                  {item.value}
                                </span>
                                <span
                                  className="tm-text-muted"
                                  style={{ fontSize: 'var(--text-xs)' }}
                                >
                                  Nguồn: “{item.citation.source_text}”
                                </span>
                                <Button
                                  type="button"
                                  size="sm"
                                  variant={active ? 'primary' : 'secondary'}
                                  className="tm-citation-btn"
                                  aria-pressed={active}
                                  onClick={() => onSelectCitation(item.citation)}
                                >
                                  Trang {item.citation.page} — Xem nguồn
                                </Button>
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </section>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
