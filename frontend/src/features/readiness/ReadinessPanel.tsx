import { useState } from 'react';
import { Badge, Button, Card, CardBody, CardHeader } from '../../components/ui';
import {
  checkReadiness,
  READINESS_ENDPOINT,
  type ReadinessCheckResult,
  type UnreachableReason,
} from './readinessClient';

type PanelState =
  | { kind: 'idle' }
  | { kind: 'checking' }
  | { kind: 'resolved'; result: ReadinessCheckResult; checkedAt: string };

export interface ReadinessPanelProps {
  fetchFn?: typeof fetch;
  timeoutMs?: number;
  compact?: boolean;
}

const UNREACHABLE_REASON_TEXT: Record<UnreachableReason, string> = {
  network_error: 'Không thể kết nối tới dịch vụ backend hoặc proxy.',
  timeout: 'Yêu cầu kiểm tra vượt quá thời gian chờ cho phép (5 giây).',
  invalid_payload: 'Phản hồi từ dịch vụ hoặc proxy không đúng hợp đồng API.',
};

function getStatusView(panelState: PanelState): {
  stateKey: string;
  label: string;
  detail: string;
  badgeVariant: 'neutral' | 'info' | 'success' | 'warning' | 'danger';
} {
  if (panelState.kind === 'idle') {
    return {
      stateKey: 'idle',
      label: 'Chưa kiểm tra',
      detail: `Nhấn "Kiểm tra kết nối" để gọi ${READINESS_ENDPOINT}.`,
      badgeVariant: 'neutral',
    };
  }

  if (panelState.kind === 'checking') {
    return {
      stateKey: 'checking',
      label: 'Đang kiểm tra kết nối...',
      detail: 'Đang gửi yêu cầu kiểm tra tới backend và PostgreSQL.',
      badgeVariant: 'info',
    };
  }

  const { result } = panelState;
  if (result.state === 'ready') {
    return {
      stateKey: 'ready',
      label: 'Hệ thống sẵn sàng',
      detail: 'HTTP 200 — Backend và cơ sở dữ liệu PostgreSQL hoạt động bình thường.',
      badgeVariant: 'success',
    };
  }

  if (result.state === 'not_ready') {
    return {
      stateKey: 'not_ready',
      label: 'Database chưa sẵn sàng',
      detail: `HTTP 503 (${result.code}) — Backend đang chạy nhưng không truy vấn được PostgreSQL.`,
      badgeVariant: 'warning',
    };
  }

  const statusSuffix = result.httpStatus !== undefined ? ` (HTTP ${result.httpStatus})` : '';
  return {
    stateKey: 'service_unreachable',
    label: 'Dịch vụ không truy cập được',
    detail: `${UNREACHABLE_REASON_TEXT[result.reason]}${statusSuffix}`,
    badgeVariant: 'danger',
  };
}

export function ReadinessPanel({ fetchFn, timeoutMs, compact = false }: ReadinessPanelProps) {
  const [panelState, setPanelState] = useState<PanelState>({ kind: 'idle' });

  const handleCheck = async () => {
    setPanelState({ kind: 'checking' });
    const result = await checkReadiness({ fetchFn, timeoutMs });
    setPanelState({
      kind: 'resolved',
      result,
      checkedAt: new Date().toLocaleTimeString('vi-VN'),
    });
  };

  const view = getStatusView(panelState);
  const isChecking = panelState.kind === 'checking';
  const buttonLabel = isChecking
    ? 'Đang kiểm tra...'
    : panelState.kind === 'idle'
      ? 'Kiểm tra kết nối'
      : 'Kiểm tra lại';

  return (
    <section aria-labelledby="readiness-heading" data-state={view.stateKey}>
      <Card className={compact ? 'tm-readiness-card--compact' : undefined}>
        <CardHeader
          title="Kiểm tra kết nối hệ thống"
          subtitle={`Kiểm tra endpoint ${READINESS_ENDPOINT} giữa Frontend, Backend và PostgreSQL.`}
          actions={<Badge variant={view.badgeVariant}>{view.label}</Badge>}
        />
        <CardBody>
          <h2 id="readiness-heading" className="tm-sr-only">
            Kiểm tra kết nối hệ thống
          </h2>
          <div role="status" aria-live="polite" className="tm-readiness-status-box">
            <p data-testid="readiness-status" className="tm-readiness-status-box__title">
              {view.label}
            </p>
            <p data-testid="readiness-detail" className="tm-readiness-status-box__detail">
              {view.detail}
            </p>
            {panelState.kind === 'resolved' && (
              <p className="tm-readiness-status-box__meta">
                Thời điểm kiểm tra (client): {panelState.checkedAt}
              </p>
            )}
          </div>

          <div style={{ marginTop: '1rem' }}>
            <Button
              type="button"
              variant="primary"
              onClick={() => void handleCheck()}
              disabled={isChecking}
            >
              {buttonLabel}
            </Button>
          </div>
        </CardBody>
      </Card>
    </section>
  );
}
