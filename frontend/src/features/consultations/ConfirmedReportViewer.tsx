import { useEffect, useRef, useState } from 'react';
import { Alert, Badge, Button, Card, CardBody, CardHeader } from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  exportConfirmedDoctorReport,
  formatConsultationError,
  type ConfirmedDetail,
  type ExportFormat,
} from './api';

export interface ConfirmedReportViewerProps {
  caseId: string;
  detail: ConfirmedDetail;
  canExport: boolean;
  onCaseLostAccess?: () => void;
  onReloadRequested?: () => void;
}

interface ExportFeedbackState {
  scopeKey: string;
  exportingFormat: ExportFormat | null;
  error: string | null;
  success: string | null;
  needsReloadAfterConflict: boolean;
}

export function ConfirmedReportViewer({
  caseId,
  detail,
  canExport,
  onCaseLostAccess,
  onReloadRequested,
}: ConfirmedReportViewerProps) {
  const { authorizedRequest, sessionId } = useAuth();
  const scopeKey = `${caseId}:${detail.summary.id}:${sessionId ?? ''}`;

  const [feedback, setFeedback] = useState<ExportFeedbackState>({
    scopeKey,
    exportingFormat: null,
    error: null,
    success: null,
    needsReloadAfterConflict: false,
  });

  const mountedRef = useRef(true);
  const activeScopeRef = useRef(scopeKey);
  const abortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortControllerRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    activeScopeRef.current = scopeKey;
    abortControllerRef.current?.abort();
  }, [scopeKey]);

  const activeFeedback =
    feedback.scopeKey === scopeKey
      ? feedback
      : {
          scopeKey,
          exportingFormat: null,
          error: null,
          success: null,
          needsReloadAfterConflict: false,
        };

  const { summary } = detail;
  const removedEdits = detail.content.edits.filter((edit) => edit.replacement === null);

  async function handleExport(format: ExportFormat) {
    if (!canExport || activeFeedback.exportingFormat !== null) {
      return;
    }
    const expectedScope = scopeKey;
    const controller = new AbortController();
    abortControllerRef.current = controller;

    setFeedback({
      scopeKey: expectedScope,
      exportingFormat: format,
      error: null,
      success: null,
      needsReloadAfterConflict: false,
    });

    try {
      const result = await authorizedRequest((token) =>
        exportConfirmedDoctorReport(token, caseId, summary.id, format, {
          signal: controller.signal,
          userActivity: true,
        }),
      );
      if (!mountedRef.current || activeScopeRef.current !== expectedScope) {
        return;
      }
      const objectUrl = URL.createObjectURL(result.blob);
      try {
        const anchor = document.createElement('a');
        anchor.href = objectUrl;
        anchor.download = result.filename;
        anchor.rel = 'noopener';
        document.body.appendChild(anchor);
        anchor.click();
        document.body.removeChild(anchor);
      } finally {
        URL.revokeObjectURL(objectUrl);
      }
      setFeedback({
        scopeKey: expectedScope,
        exportingFormat: null,
        error: null,
        success: `Đã xuất bản xác nhận v${summary.version} (${format.toUpperCase()}).`,
        needsReloadAfterConflict: false,
      });
    } catch (error: unknown) {
      if (!mountedRef.current || activeScopeRef.current !== expectedScope) {
        return;
      }
      if (error instanceof ApiClientError && error.status === 404) {
        onCaseLostAccess?.();
        return;
      }
      const isConflict =
        error instanceof ApiClientError &&
        error.status === 409 &&
        (error.code === 'DOCTOR_REPORT_EXPORT_CHANGED' ||
          error.code === 'CONFIRMED_EXPORT_CHANGED');
      setFeedback({
        scopeKey: expectedScope,
        exportingFormat: null,
        error: formatConsultationError(error),
        success: null,
        needsReloadAfterConflict: isConflict,
      });
    }
  }

  return (
    <Card>
      <CardHeader
        title={`Bản bác sĩ xác nhận v${summary.version}`}
        subtitle={`Xác nhận lúc ${new Date(summary.confirmedAt).toLocaleString('vi-VN')}`}
        actions={
          <div className="tm-report-badges">
            <Badge variant={summary.isCurrent ? 'success' : 'neutral'}>
              {summary.isCurrent ? 'Bản xác nhận hiện hành' : 'Bản xác nhận lịch sử'}
            </Badge>
            {summary.source.stale && <Badge variant="warning">Nguồn đã thay đổi (stale)</Badge>}
            {canExport && (
              <>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={activeFeedback.exportingFormat !== null}
                  onClick={() => void handleExport('pdf')}
                >
                  {activeFeedback.exportingFormat === 'pdf' ? 'Đang xuất PDF...' : 'Xuất PDF'}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={activeFeedback.exportingFormat !== null}
                  onClick={() => void handleExport('json')}
                >
                  {activeFeedback.exportingFormat === 'json' ? 'Đang xuất JSON...' : 'Xuất JSON'}
                </Button>
              </>
            )}
          </div>
        }
      />
      <CardBody>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
          <Alert variant="info">
            <strong>Bản bác sĩ xác nhận (bất biến):</strong> Tài liệu hỗ trợ chuẩn bị hội chẩn —
            Không thay thế chẩn đoán xác định hoặc chỉ định điều trị.
          </Alert>

          {(!summary.isCurrent || summary.source.stale || summary.source.generatorChanged) && (
            <Alert variant="warning">
              {!summary.isCurrent && (
                <span>Đây là phiên bản xác nhận lịch sử, không phải bản hiện hành của ca. </span>
              )}
              {summary.source.stale && (
                <span>
                  Nguồn hồ sơ/X-quang đã thay đổi so với bản AI gốc của phiên bản xác nhận này.{' '}
                </span>
              )}
              {summary.source.generatorChanged && (
                <span>Phiên bản AI generator hiện tại đã thay đổi.</span>
              )}
            </Alert>
          )}

          {activeFeedback.error && (
            <Alert variant="danger">
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                <span>{activeFeedback.error}</span>
                {activeFeedback.needsReloadAfterConflict && onReloadRequested && (
                  <div>
                    <Button type="button" size="sm" variant="secondary" onClick={onReloadRequested}>
                      Tải lại phiên bản xác nhận
                    </Button>
                  </div>
                )}
              </div>
            </Alert>
          )}

          {activeFeedback.success && <Alert variant="success">{activeFeedback.success}</Alert>}

          <dl className="tm-dl">
            <dt>Bác sĩ xác nhận</dt>
            <dd className="tm-mono" title={summary.confirmedBy}>
              {summary.confirmedBy.length <= 14
                ? summary.confirmedBy
                : `${summary.confirmedBy.slice(0, 8)}…${summary.confirmedBy.slice(-4)}`}
            </dd>
            <dt>Bản AI tham chiếu</dt>
            <dd className="tm-mono" title={summary.aiReportId}>
              {summary.aiReportId.length <= 14
                ? summary.aiReportId
                : `${summary.aiReportId.slice(0, 8)}…${summary.aiReportId.slice(-4)}`}
            </dd>
          </dl>

          <div className="tm-report-section">
            <h3>Nhận định hiệu lực đã xác nhận</h3>
            {detail.statements.length === 0 ? (
              <p className="tm-muted">Không còn nhận định hiệu lực nào trong bản xác nhận.</p>
            ) : (
              <ul className="tm-consultation-statement-list">
                {detail.statements.map((stmt) => (
                  <li key={stmt.statementId} className="tm-consultation-statement-item">
                    <div className="tm-consultation-statement-item__head">
                      <span className="tm-mono">{stmt.statementId}</span>
                      <Badge variant={stmt.origin === 'AI_GENERATED' ? 'info' : 'primary'}>
                        {stmt.origin === 'AI_GENERATED'
                          ? 'AI_GENERATED · AI sơ bộ'
                          : 'DOCTOR_AUTHORED · Bác sĩ biên soạn'}
                      </Badge>
                    </div>
                    <p>{stmt.text}</p>
                    <p className="tm-muted tm-report-small">
                      {stmt.origin === 'AI_GENERATED'
                        ? `Bằng chứng AI: ${stmt.evidenceIds.join(', ') || 'Chưa có dữ liệu'}`
                        : 'Không gắn citation AI cho nội dung bác sĩ chỉnh sửa.'}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {removedEdits.length > 0 && (
            <div className="tm-report-section">
              <h3>Nhận định AI đã được bác sĩ loại bỏ</h3>
              <ul className="tm-report-list">
                {removedEdits.map((edit) => (
                  <li key={edit.statementId} className="tm-muted">
                    <span className="tm-mono">{edit.statementId}</span> — Đã loại bỏ khỏi bản xác
                    nhận.
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="tm-report-section">
            <h3>Ghi chú bổ sung của bác sĩ</h3>
            <p>{detail.content.notes ?? 'Chưa có dữ liệu'}</p>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}
