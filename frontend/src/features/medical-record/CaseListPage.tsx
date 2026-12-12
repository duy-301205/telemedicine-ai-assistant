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
import { CaseStatusBadges } from './CaseStatusBadges';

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
  const [searchInput, setSearchInput] = useState('');
  const [caseCode, setCaseCode] = useState('');

  const loadInitialCases = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setLoadError(null);
      try {
        const page = await authorizedRequest((token) =>
          listCases(token, { limit: 25, caseCode }, { signal }),
        );
        if (signal?.aborted) return;
        setItems(page.items);
        setNextCursor(page.next_cursor);
      } catch (error: unknown) {
        if (!signal?.aborted) setLoadError(formatMedicalRecordError(error));
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [authorizedRequest, caseCode],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    const controller = new AbortController();
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadInitialCases(controller.signal);
      }
      return undefined;
    });
    return () => controller.abort();
  }, [authStatus, loadInitialCases]);

  const handleLoadMoreCases = async () => {
    if (!nextCursor || loadingMore) {
      return;
    }
    setLoadingMore(true);
    try {
      const page = await authorizedRequest((token) =>
        listCases(token, { limit: 25, cursor: nextCursor, caseCode }),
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
          <form
            className="tm-page-header__actions"
            role="search"
            aria-label="Tìm ca bệnh"
            onSubmit={(event) => {
              event.preventDefault();
              setCaseCode(searchInput.trim().toUpperCase());
            }}
          >
            <label htmlFor="case-code-search">Mã ca bệnh</label>
            <input
              id="case-code-search"
              className="tm-input"
              type="search"
              value={searchInput}
              placeholder="MC001"
              pattern="[Mm][Cc][0-9]{1,19}"
              maxLength={21}
              onChange={(event) => setSearchInput(event.target.value)}
              style={{ width: '12rem', maxWidth: '100%' }}
            />
            <Button type="submit" variant="secondary" disabled={loadingMore}>
              Tìm ca
            </Button>
            {caseCode && (
              <Button
                type="button"
                variant="ghost"
                disabled={loadingMore}
                onClick={() => {
                  setSearchInput('');
                  setCaseCode('');
                }}
              >
                Xóa bộ lọc
              </Button>
            )}
          </form>
          <div style={{ marginTop: '1rem' }}>
            {loading ? (
              <LoadingState message="Đang tải danh sách ca bệnh..." />
            ) : loadError ? (
              <ErrorState message={loadError} onRetry={() => void loadInitialCases()} />
            ) : items.length === 0 ? (
              <EmptyState
                message={
                  caseCode
                    ? 'Không tìm thấy ca bệnh với mã này.'
                    : 'Chưa có ca bệnh nào. Hãy tạo ca bệnh hoặc yêu cầu bác sĩ phụ trách cấp quyền thành viên.'
                }
              />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                <DataTable headers={['Mã ca bệnh', 'Trạng thái', 'Thời điểm tạo', 'Thao tác']}>
                  {items.map((row) => (
                    <tr key={row.id}>
                      <td>
                        <Link
                          to={`/medical-record/cases/${row.id}`}
                          className="tm-mono"
                          title={row.case_code ?? row.id}
                          aria-label={row.case_code ?? row.id}
                        >
                          {row.case_code ?? formatShortCaseId(row.id)}
                        </Link>
                      </td>
                      <td>
                        <CaseStatusBadges item={row} />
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
          </div>
        </CardBody>
      </Card>

      <CreateCaseDialog open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
