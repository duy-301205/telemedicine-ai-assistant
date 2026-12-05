import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  DataTable,
  EmptyState,
  ErrorState,
  LoadingState,
  Pagination,
} from '../../components/ui';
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
  'CASE_CREATED',
  'CASE_ACCESS_GRANTED',
  'CASE_ACCESS_REVOKED',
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

  return (
    <Card>
      <CardHeader
        title="Nhật ký kiểm toán"
        subtitle="Chỉ đọc · Lưu giữ tối đa 90 ngày (sắp xếp theo thời điểm giảm dần)."
        actions={<Badge variant="neutral">Read-Only</Badge>}
      />
      <CardBody>
        <div className="tm-toolbar">
          <span className="tm-toolbar__label">Lọc trên trang hiện tại:</span>
          <select
            className="tm-select tm-toolbar__control"
            aria-label="Lọc theo hành động"
            value={actionFilter}
            onChange={(event) => setActionFilter(event.target.value as 'ALL' | AuditAction)}
          >
            <option value="ALL">Tất cả hành động</option>
            {AUDIT_ACTIONS.map((action) => (
              <option key={action} value={action}>
                {action}
              </option>
            ))}
          </select>

          <select
            className="tm-select tm-toolbar__control--compact"
            aria-label="Lọc theo kết quả"
            value={outcomeFilter}
            onChange={(event) => setOutcomeFilter(event.target.value as 'ALL' | AuditOutcome)}
          >
            <option value="ALL">Tất cả kết quả</option>
            <option value="SUCCESS">SUCCESS</option>
            <option value="FAILURE">FAILURE</option>
            <option value="DENIED">DENIED</option>
          </select>

          <select
            className="tm-select tm-toolbar__control--compact"
            aria-label="Số dòng mỗi trang"
            value={pageSize}
            onChange={(event) => {
              setPageSize(Number(event.target.value));
              setPage(1);
            }}
          >
            <option value={10}>10 / trang</option>
            <option value={20}>20 / trang</option>
            <option value={50}>50 / trang</option>
            <option value={100}>100 / trang</option>
          </select>
        </div>

        {loading && <LoadingState message="Đang tải nhật ký kiểm toán..." />}

        {errorMessage && (
          <ErrorState message={errorMessage} onRetry={() => void loadAuditLogs(page, pageSize)} />
        )}

        {!loading && !errorMessage && filteredItems.length === 0 && (
          <EmptyState message="Không có bản ghi kiểm toán nào." />
        )}

        {!loading && !errorMessage && filteredItems.length > 0 && (
          <DataTable headers={['Thời điểm (UTC)', 'Hành động', 'Kết quả', 'Tác nhân', 'Đối tượng']}>
            {filteredItems.map((record) => (
              <tr key={record.id}>
                <td className="tm-mono" style={{ whiteSpace: 'nowrap' }}>
                  {record.timestamp}
                </td>
                <td style={{ fontWeight: 600 }}>{record.action}</td>
                <td>
                  <Badge
                    variant={
                      record.outcome === 'SUCCESS'
                        ? 'success'
                        : record.outcome === 'DENIED'
                          ? 'warning'
                          : 'danger'
                    }
                  >
                    {record.outcome}
                  </Badge>
                </td>
                <td className="tm-mono">{formatActor(record.actor)}</td>
                <td className="tm-mono">{formatTarget(record.target)}</td>
              </tr>
            ))}
          </DataTable>
        )}

        {data && (
          <Pagination
            page={data.page}
            pageSize={data.page_size}
            total={data.total}
            itemLabel="bản ghi"
            loading={loading}
            onPageChange={setPage}
          />
        )}
      </CardBody>
    </Card>
  );
}
