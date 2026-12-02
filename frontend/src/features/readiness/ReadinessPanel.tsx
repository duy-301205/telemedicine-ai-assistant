import { useState } from 'react';
import {
  checkReadiness,
  READINESS_ENDPOINT,
  type ReadinessCheckResult,
  type UnreachableReason,
} from './readinessClient';

type PanelState =
  { kind: 'idle' } | { kind: 'checking' } | { kind: 'resolved'; result: ReadinessCheckResult };

export interface ReadinessPanelProps {
  fetchFn?: typeof fetch;
  timeoutMs?: number;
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
  badgeColor: string;
  borderColor: string;
  backgroundColor: string;
} {
  if (panelState.kind === 'idle') {
    return {
      stateKey: 'idle',
      label: 'Chưa kiểm tra',
      detail: `Nhấn "Kiểm tra kết nối" để gọi ${READINESS_ENDPOINT}.`,
      badgeColor: '#475569',
      borderColor: '#cbd5e1',
      backgroundColor: '#f8fafc',
    };
  }

  if (panelState.kind === 'checking') {
    return {
      stateKey: 'checking',
      label: 'Đang kiểm tra kết nối...',
      detail: 'Đang gửi yêu cầu kiểm tra tới backend và PostgreSQL.',
      badgeColor: '#1d4ed8',
      borderColor: '#93c5fd',
      backgroundColor: '#eff6ff',
    };
  }

  const { result } = panelState;
  if (result.state === 'ready') {
    return {
      stateKey: 'ready',
      label: 'Hệ thống sẵn sàng',
      detail: 'HTTP 200 — Backend và cơ sở dữ liệu PostgreSQL hoạt động bình thường.',
      badgeColor: '#15803d',
      borderColor: '#86efac',
      backgroundColor: '#f0fdf4',
    };
  }

  if (result.state === 'not_ready') {
    return {
      stateKey: 'not_ready',
      label: 'Database chưa sẵn sàng',
      detail: `HTTP 503 (${result.code}) — Backend đang chạy nhưng không truy vấn được PostgreSQL.`,
      badgeColor: '#b45309',
      borderColor: '#fcd34d',
      backgroundColor: '#fffbeb',
    };
  }

  const statusSuffix = result.httpStatus !== undefined ? ` (HTTP ${result.httpStatus})` : '';
  return {
    stateKey: 'service_unreachable',
    label: 'Dịch vụ không truy cập được',
    detail: `${UNREACHABLE_REASON_TEXT[result.reason]}${statusSuffix}`,
    badgeColor: '#b91c1c',
    borderColor: '#fca5a5',
    backgroundColor: '#fef2f2',
  };
}

export function ReadinessPanel({ fetchFn, timeoutMs }: ReadinessPanelProps) {
  const [panelState, setPanelState] = useState<PanelState>({ kind: 'idle' });

  const handleCheck = async () => {
    setPanelState({ kind: 'checking' });
    const result = await checkReadiness({ fetchFn, timeoutMs });
    setPanelState({ kind: 'resolved', result });
  };

  const view = getStatusView(panelState);
  const isChecking = panelState.kind === 'checking';
  const buttonLabel = isChecking
    ? 'Đang kiểm tra...'
    : panelState.kind === 'idle'
      ? 'Kiểm tra kết nối'
      : 'Kiểm tra lại';

  return (
    <section
      aria-labelledby="readiness-heading"
      data-state={view.stateKey}
      style={{
        maxWidth: '36rem',
        margin: '3rem auto',
        padding: '1.5rem',
        borderRadius: '0.75rem',
        border: `1px solid ${view.borderColor}`,
        backgroundColor: view.backgroundColor,
        fontFamily: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
        color: '#0f172a',
      }}
    >
      <header style={{ marginBottom: '1rem' }}>
        <p
          style={{
            margin: 0,
            fontSize: '0.75rem',
            fontWeight: 600,
            textTransform: 'uppercase',
            letterSpacing: '0.05em',
            color: '#475569',
          }}
        >
          Telemedicine AI Prototype · 001 Foundation
        </p>
        <h1
          id="readiness-heading"
          style={{ margin: '0.25rem 0 0', fontSize: '1.375rem', fontWeight: 700 }}
        >
          Kiểm tra kết nối nền tảng
        </h1>
      </header>

      <div
        role="status"
        aria-live="polite"
        style={{
          padding: '1rem',
          borderRadius: '0.5rem',
          backgroundColor: '#ffffff',
          border: '1px solid #e2e8f0',
          marginBottom: '1rem',
        }}
      >
        <p
          data-testid="readiness-status"
          style={{
            margin: 0,
            fontSize: '1.05rem',
            fontWeight: 700,
            color: view.badgeColor,
          }}
        >
          {view.label}
        </p>
        <p
          data-testid="readiness-detail"
          style={{
            margin: '0.5rem 0 0',
            fontSize: '0.9rem',
            color: '#334155',
            lineHeight: 1.5,
          }}
        >
          {view.detail}
        </p>
      </div>

      <button
        type="button"
        onClick={() => void handleCheck()}
        disabled={isChecking}
        style={{
          padding: '0.625rem 1.25rem',
          borderRadius: '0.5rem',
          border: 'none',
          backgroundColor: isChecking ? '#94a3b8' : '#0f172a',
          color: '#ffffff',
          fontSize: '0.95rem',
          fontWeight: 600,
          cursor: isChecking ? 'not-allowed' : 'pointer',
        }}
      >
        {buttonLabel}
      </button>
    </section>
  );
}
