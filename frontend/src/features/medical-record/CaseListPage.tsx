import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router';
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  DataTable,
  EmptyState,
  ErrorState,
  IconPlus,
  LoadingState,
  PageHeader,
} from '../../components/ui';
import { useAuth } from '../authentication/useAuth';
import { CreateCaseDialog } from './CreateCaseDialog';
import { formatMedicalRecordError, listCases, type CaseSummary } from './apiClient';

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString('vi-VN');
}

function formatShortCaseId(id: string): string {
  if (id.length <= 14) {
    return id;
  }
  return `${id.slice(0, 8)}…${id.slice(-4)}`;
}

export function CaseListPage() {
  const { status: authStatus, authorizedRequest } = useAuth();

  const [items, setItems] = useState<CaseSummary[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const loadInitialCases = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const page = await authorizedRequest((token) => listCases(token, { limit: 25 }));
      setItems(page.items);
      setNextCursor(page.next_cursor);
    } catch (error: unknown) {
      setLoadError(formatMedicalRecordError(error));
    } finally {
      setLoading(false);
    }
  }, [authorizedRequest]);

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) {
        return loadInitialCases();
      }
      return undefined;
    });
    return () => {
      cancelled = true;
    };
  }, [authStatus, loadInitialCases]);

  const handleLoadMoreCases = async () => {
    if (!nextCursor || loadingMore) {
      return;
    }
    setLoadingMore(true);
    try {
      const page = await authorizedRequest((token) =>
        listCases(token, { limit: 25, cursor: nextCursor }),
      );
      setItems((prev) => [...prev, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch (error: unknown) {
      setLoadError(formatMedicalRecordError(error));
    } finally {
      setLoadingMore(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <PageHeader
        title="Quản lý ca bệnh"
        subtitle="Danh sách các ca bệnh bạn phụ trách hoặc được cấp quyền truy cập để tiếp nhận và đối chiếu hồ sơ."
        actions={
          <Button type="button" variant="primary" onClick={() => setCreateOpen(true)}>
            <IconPlus />
            <span>Tạo ca bệnh</span>
          </Button>
        }
      />

      <Card>
        <CardHeader
          title="Danh sách ca bệnh được cấp quyền"
          subtitle="Hiển thị các ca bệnh theo thứ tự tiếp nhận mới nhất."
        />
        <CardBody>
          {loading ? (
            <LoadingState message="Đang tải danh sách ca bệnh..." />
          ) : loadError ? (
            <ErrorState message={loadError} onRetry={() => void loadInitialCases()} />
          ) : items.length === 0 ? (
            <EmptyState message="Chưa có ca bệnh nào. Hãy nhấn &ldquo;Tạo ca bệnh&rdquo; hoặc yêu cầu bác sĩ phụ trách cấp quyền thành viên." />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              <DataTable headers={['Mã ca bệnh', 'Thời điểm tạo', 'Thao tác']}>
                {items.map((row) => (
                  <tr key={row.id}>
                    <td>
                      <Link
                        to={`/medical-record/cases/${row.id}`}
                        className="tm-mono"
                        title={row.id}
                        aria-label={row.id}
                      >
                        {formatShortCaseId(row.id)}
                      </Link>
                    </td>
                    <td>{formatTimestamp(row.created_at)}</td>
                    <td>
                      <Link to={`/medical-record/cases/${row.id}`}>
                        <Button variant="secondary" size="sm">
                          Mở chi tiết
                        </Button>
                      </Link>
                    </td>
                  </tr>
                ))}
              </DataTable>
              {nextCursor && (
                <div>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={loadingMore}
                    onClick={() => void handleLoadMoreCases()}
                  >
                    {loadingMore ? 'Đang tải...' : 'Tải thêm ca bệnh'}
                  </Button>
                </div>
              )}
            </div>
          )}
        </CardBody>
      </Card>

      <CreateCaseDialog open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
