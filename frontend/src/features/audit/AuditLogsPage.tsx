import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ApiClientError,
  listAuditLogs,
  type AuditAction,
  type AuditActor,
  type AuditOutcome,
  type AuditPage,
  type AuditTarget,
} from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';

function formatActor(actor: AuditActor | null): string {
  if (!actor) {
    return 'Chưa xác định';
  }
  if (actor.kind === 'OPERATOR') {
    return actor.operator_ref ? `OPERATOR (${actor.operator_ref})` : 'OPERATOR (chưa xác định)';
  }
  if (actor.kind === 'SYSTEM') {
    return 'SYSTEM';
  }
  return actor.id ? `USER (${actor.id})` : 'USER (chưa xác định)';
}

function formatTarget(target: AuditTarget | null): string {
  if (!target) {
    return 'Chưa xác định';
  }
  return `${target.kind} (${target.id})`;
}

function formatAuditError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code === 'ACCESS_DENIED') {
      return 'Bạn không có quyền đọc nhật ký kiểm toán.';
    }
    if (
      error.category === 'unavailable' ||
      error.category === 'network' ||
      error.category === 'timeout'
    ) {
      return 'Không thể tải nhật ký kiểm toán do lỗi kết nối hoặc dịch vụ tạm ngưng.';
    }
    return error.message;
  }
  return 'Đã xảy ra lỗi khi tải nhật ký kiểm toán.';
}

const AUDIT_ACTIONS: readonly AuditAction[] = [
  'LOGIN',
  'LOGIN_RATE_LIMITED',
  'REFRESH',
  'LOGOUT',
  'SESSION_REVOKED',
  'PASSWORD_CHANGED',
  'PASSWORD_RESET',
  'BOOTSTRAP',
  'USER_CREATED',
  'USER_UPDATED',
  'ROLE_CHANGED',
  'USER_LOCKED',
  'USER_UNLOCKED',
  'ACCESS_DENIED',
];

export function AuditLogsPage() {
  const { status, authorizedRequest } = useAuth();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [data, setData] = useState<AuditPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [actionFilter, setActionFilter] = useState<'ALL' | AuditAction>('ALL');
  const [outcomeFilter, setOutcomeFilter] = useState<'ALL' | AuditOutcome>('ALL');

  const loadAuditLogs = useCallback(
    async (targetPage: number, targetPageSize: number) => {
      setLoading(true);
      setErrorMessage(null);
      try {
        const result = await authorizedRequest((token) =>
          listAuditLogs(
            token,
            { page: targetPage, page_size: targetPageSize },
            { userActivity: true },
          ),
        );
        setData(result);
      } catch (error: unknown) {
        setErrorMessage(formatAuditError(error));
      } finally {
        setLoading(false);
      }
    },
    [authorizedRequest],
  );

  useEffect(() => {
    if (status !== 'authenticated') {
      return;
    }
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) {
        return loadAuditLogs(page, pageSize);
      }
      return undefined;
    });
    return () => {
      cancelled = true;
    };
  }, [status, loadAuditLogs, page, pageSize]);

  const filteredItems = useMemo(() => {
    if (!data) {
      return [];
    }
    return data.items.filter((item) => {
      if (actionFilter !== 'ALL' && item.action !== actionFilter) {
        return false;
      }
      if (outcomeFilter !== 'ALL' && item.outcome !== outcomeFilter) {
        return false;
      }
      return true;
    });
  }, [data, actionFilter, outcomeFilter]);

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <section
      style={{
        backgroundColor: '#ffffff',
        border: '1px solid #cbd5e1',
        borderRadius: '0.75rem',
        padding: '1.5rem',
      }}
    >
      <header style={{ marginBottom: '1.25rem' }}>
        <h1 style={{ margin: 0, fontSize: '1.375rem' }}>Nhật ký kiểm toán</h1>
        <p style={{ margin: '0.25rem 0 0', color: '#475569', fontSize: '0.9rem' }}>
          Chỉ đọc · Lưu giữ tối đa 90 ngày (sắp xếp theo thời điểm giảm dần).
        </p>
      </header>

      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: '0.75rem',
          marginBottom: '1rem',
          alignItems: 'center',
        }}
      >
        <span style={{ fontSize: '0.825rem', color: '#475569', fontWeight: 600 }}>
          Lọc trên trang hiện tại:
        </span>
        <select
          aria-label="Lọc theo hành động"
          value={actionFilter}
          onChange={(event) => setActionFilter(event.target.value as 'ALL' | AuditAction)}
          style={{ padding: '0.5rem', borderRadius: '0.4rem', border: '1px solid #cbd5e1' }}
        >
          <option value="ALL">Tất cả hành động</option>
          {AUDIT_ACTIONS.map((action) => (
            <option key={action} value={action}>
              {action}
            </option>
          ))}
        </select>

        <select
          aria-label="Lọc theo kết quả"
          value={outcomeFilter}
          onChange={(event) => setOutcomeFilter(event.target.value as 'ALL' | AuditOutcome)}
          style={{ padding: '0.5rem', borderRadius: '0.4rem', border: '1px solid #cbd5e1' }}
        >
          <option value="ALL">Tất cả kết quả</option>
          <option value="SUCCESS">SUCCESS</option>
          <option value="FAILURE">FAILURE</option>
          <option value="DENIED">DENIED</option>
        </select>

        <select
          aria-label="Số dòng mỗi trang"
          value={pageSize}
          onChange={(event) => {
            setPageSize(Number(event.target.value));
            setPage(1);
          }}
          style={{ padding: '0.5rem', borderRadius: '0.4rem', border: '1px solid #cbd5e1' }}
        >
          <option value={10}>10 / trang</option>
          <option value={20}>20 / trang</option>
          <option value={50}>50 / trang</option>
          <option value={100}>100 / trang</option>
        </select>
      </div>

      {loading && (
        <p role="status" style={{ color: '#475569' }}>
          Đang tải nhật ký kiểm toán...
        </p>
      )}

      {errorMessage && (
        <div
          role="alert"
          style={{
            padding: '0.75rem',
            borderRadius: '0.5rem',
            border: '1px solid #fca5a5',
            backgroundColor: '#fef2f2',
            color: '#991b1b',
            marginBottom: '1rem',
          }}
        >
          {errorMessage}{' '}
          <button type="button" onClick={() => void loadAuditLogs(page, pageSize)}>
            Thử lại
          </button>
        </div>
      )}

      {!loading && !errorMessage && filteredItems.length === 0 && (
        <p style={{ color: '#475569', padding: '1rem 0' }}>Không có bản ghi kiểm toán nào.</p>
      )}

      {!loading && !errorMessage && filteredItems.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.875rem' }}>
            <thead>
              <tr style={{ borderBottom: '2px solid #e2e8f0', textAlign: 'left' }}>
                <th style={{ padding: '0.65rem 0.5rem' }}>Thời điểm (UTC)</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Hành động</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Kết quả</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Tác nhân</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Đối tượng</th>
              </tr>
            </thead>
            <tbody>
              {filteredItems.map((record) => (
                <tr key={record.id} style={{ borderBottom: '1px solid #e2e8f0' }}>
                  <td style={{ padding: '0.65rem 0.5rem', whiteSpace: 'nowrap' }}>
                    {record.timestamp}
                  </td>
                  <td style={{ padding: '0.65rem 0.5rem', fontWeight: 600 }}>{record.action}</td>
                  <td style={{ padding: '0.65rem 0.5rem' }}>{record.outcome}</td>
                  <td style={{ padding: '0.65rem 0.5rem' }}>{formatActor(record.actor)}</td>
                  <td style={{ padding: '0.65rem 0.5rem' }}>{formatTarget(record.target)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data && (
        <footer
          style={{
            marginTop: '1rem',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '0.75rem',
            fontSize: '0.875rem',
            color: '#475569',
          }}
        >
          <span>
            Trang {data.page} / {totalPages} (Tổng {data.total} bản ghi)
          </span>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button
              type="button"
              disabled={loading || page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              Trang trước
            </button>
            <button
              type="button"
              disabled={loading || page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
            >
              Trang sau
            </button>
          </div>
        </footer>
      )}
    </section>
  );
}
