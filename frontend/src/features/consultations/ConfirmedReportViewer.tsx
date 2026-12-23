import { ClinicalStatements } from '../reports/ClinicalStatements';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Alert, Badge, Button, Card, CardBody, CardHeader } from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import type { ReportDetail, ReportGroup } from '../reports/api';
import {
  exportConfirmedDoctorReport,
  formatConsultationError,
  type ConfirmedDetail,
  type EffectiveStatement,
  type ExportFormat,
} from './api';

const GROUP_LABELS: { key: ReportGroup; label: string }[] = [
  { key: 'symptoms', label: '1. Triệu chứng' },
  { key: 'medical_history', label: '2. Tiền sử' },
  { key: 'medications', label: '3. Thuốc' },
  { key: 'allergies', label: '4. Dị ứng' },
  { key: 'lab_test_times', label: '5. Thời điểm xét nghiệm' },
  { key: 'xray', label: '6. Kết quả X-quang' },
];

export interface ConfirmedReportViewerProps {
  caseId: string;
  detail: ConfirmedDetail;
  canExport: boolean;
  aiReport?: ReportDetail | null;
  title?: string;
  subtitle?: string;
  headerActions?: ReactNode;
  onCaseLostAccess?: () => void;
  onReloadRequested?: () => void;
}

function inferStatementGroup(stmt: EffectiveStatement): ReportGroup | null {
  const id = stmt.statementId.toLowerCase();
  if (id.includes('symptoms')) return 'symptoms';
  if (id.includes('medical_history')) return 'medical_history';
  if (id.includes('medications')) return 'medications';
  if (id.includes('allergies')) return 'allergies';
  if (id.includes('lab_test_times')) return 'lab_test_times';
  if (id.includes('xray')) return 'xray';

  const text = stmt.text.trim();
  if (text.startsWith('Triệu chứng:')) return 'symptoms';
  if (text.startsWith('Tiền sử:')) return 'medical_history';
  if (text.startsWith('Thuốc:')) return 'medications';
  if (text.startsWith('Dị ứng:')) return 'allergies';
  if (text.startsWith('Thời điểm xét nghiệm:')) return 'lab_test_times';
  if (text.startsWith('Mock AI X-quang') || text.startsWith('X-quang')) return 'xray';
  return null;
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
  aiReport = null,
  title,
  subtitle,
  headerActions,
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

  const sourceReport = aiReport?.report.id === summary.aiReportId ? aiReport : null;
  const aiStatementMap = useMemo(() => {
    const map = new Map<string, { group: ReportGroup; text: string }>();
    for (const stmt of sourceReport?.report.statements ?? []) {
      map.set(stmt.id, { group: stmt.group, text: stmt.text });
    }
    return map;
  }, [sourceReport]);

  const groupedStatements = useMemo(() => {
    const map = new Map<ReportGroup, EffectiveStatement[]>();
    for (const { key } of GROUP_LABELS) {
      map.set(key, []);
    }
    const ungrouped: EffectiveStatement[] = [];
    let hasAnyGrouped = false;
    for (const stmt of detail.statements) {
      const group = aiStatementMap.get(stmt.statementId)?.group ?? inferStatementGroup(stmt);
      if (group && map.has(group)) {
        map.get(group)!.push(stmt);
        hasAnyGrouped = true;
      } else {
        ungrouped.push(stmt);
      }
    }
    if (!hasAnyGrouped) {
      return null;
    }
    return { byGroup: map, ungrouped };
  }, [aiStatementMap, detail.statements]);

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
    <Card data-testid="confirmed-report-card">
      <CardHeader
        title={
          title ??
          (headerActions
            ? `BÁO CÁO HỘI CHẨN · v${summary.version}`
            : `Bản bác sĩ xác nhận v${summary.version}`)
        }
        subtitle={
          subtitle ??
          `Bác sĩ xác nhận: ${detail.doctorName || 'Chưa có tên hiển thị'} · Thời gian: ${new Date(summary.confirmedAt).toLocaleString('vi-VN')}`
        }
        actions={
          <div className="tm-report-toolbar-actions">
            {headerActions}
            {canExport && (
              <>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={activeFeedback.exportingFormat !== null}
                  onClick={() => void handleExport('pdf')}
                  data-testid="confirmed-export-pdf-btn"
                >
                  {activeFeedback.exportingFormat === 'pdf' ? 'Đang xuất PDF...' : 'Xuất PDF'}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={activeFeedback.exportingFormat !== null}
                  onClick={() => void handleExport('json')}
                  data-testid="confirmed-export-json-btn"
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
          <div className="tm-report-badges">
            <Badge variant="success">Đã xác nhận ✓</Badge>
            <Badge variant={summary.isCurrent ? 'primary' : 'neutral'}>
              {summary.isCurrent ? 'Bản hiện hành' : 'Phiên bản lịch sử'}
            </Badge>
            {summary.source.stale && <Badge variant="warning">Nguồn đã thay đổi</Badge>}
          </div>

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

          <div className="tm-report-section tm-confirmed-section">
            <h3>Nội dung báo cáo đã xác nhận</h3>
            {detail.statements.length === 0 ? (
              <p className="tm-muted">Không còn nhận định hiệu lực nào trong bản xác nhận.</p>
            ) : groupedStatements ? (
              <div className="tm-report-groups">
                {GROUP_LABELS.map(({ key, label }) => {
                  const prefix = label.replace(/^\d+\.\s*/, '') + ':';
                  const stmts = groupedStatements.byGroup.get(key) ?? [];
                  return (
                    <div key={key} className="tm-report-group-block">
                      <h4>{label}</h4>
                      {stmts.length > 0 ? (
                        <ClinicalStatements
                          title={label}
                          prefix={prefix}
                          rows={sourceReport?.clinicalRows}
                          statements={stmts.map((stmt) => ({
                            id: stmt.statementId,
                            text: stmt.text,
                            edited: stmt.origin !== 'AI_GENERATED',
                          }))}
                        />
                      ) : (
                        <p className="tm-text-muted tm-report-small">
                          Không có nhận định hiệu lực.
                        </p>
                      )}
                    </div>
                  );
                })}
                {groupedStatements.ungrouped.length > 0 && (
                  <div className="tm-report-group-block">
                    <h4>Nhận định khác</h4>
                    <ul className="tm-report-list">
                      {groupedStatements.ungrouped.map((stmt) => (
                        <li key={stmt.statementId}>
                          <span>{stmt.text}</span>{' '}
                          {stmt.origin !== 'AI_GENERATED' && (
                            <Badge variant="primary">Bác sĩ chỉnh sửa</Badge>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <ClinicalStatements
                title="Nhận định"
                prefix=""
                statements={detail.statements.map((stmt) => ({
                  id: stmt.statementId,
                  text: stmt.text,
                  edited: stmt.origin !== 'AI_GENERATED',
                }))}
              />
            )}
          </div>

          {removedEdits.length > 0 && (
            <div className="tm-report-section tm-confirmed-section">
              <h3>Nhận định AI đã được bác sĩ loại bỏ ({removedEdits.length})</h3>
              <ul className="tm-report-list">
                {removedEdits.map((edit, idx) => {
                  const orig = aiStatementMap.get(edit.statementId);
                  return (
                    <li key={edit.statementId} className="tm-muted">
                      {orig
                        ? `Đã loại bỏ: “${orig.text}”`
                        : `Nhận định #${idx + 1} đã được bác sĩ loại bỏ khỏi bản xác nhận.`}
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          <div className="tm-report-section tm-confirmed-section">
            <h3>Ghi chú bổ sung của bác sĩ</h3>
            <p>{detail.content.notes ?? 'Chưa có ghi chú bổ sung.'}</p>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}
