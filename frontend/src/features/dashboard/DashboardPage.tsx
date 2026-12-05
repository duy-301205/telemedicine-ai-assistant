import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router';
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  DataTable,
  EmptyState,
  ErrorState,
  IconClipboard,
  IconPlus,
  IconServer,
  IconUsers,
  LoadingState,
  PageHeader,
} from '../../components/ui';
import { listAuditLogs, listUsers, type AuditRecord, type User } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import { CreateCaseDialog } from '../medical-record/CreateCaseDialog';
import { formatMedicalRecordError, listCases, type CaseSummary } from '../medical-record/apiClient';
import { checkReadiness, type ReadinessCheckResult } from '../readiness/readinessClient';

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString('vi-VN');
}

function AdminDashboard() {
  const { user, authorizedRequest } = useAuth();
  const [recentUsers, setRecentUsers] = useState<User[]>([]);
  const [totalUsers, setTotalUsers] = useState<number>(0);
  const [recentAudits, setRecentAudits] = useState<AuditRecord[]>([]);
  const [totalAudits, setTotalAudits] = useState<number>(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [readiness, setReadiness] = useState<ReadinessCheckResult | null>(null);

  const loadSummary = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const [usersPage, auditsPage, health] = await Promise.all([
          authorizedRequest((token) =>
            listUsers(token, { page: 1, page_size: 5 }, { signal, userActivity: false }),
          ),
          authorizedRequest((token) =>
            listAuditLogs(token, { page: 1, page_size: 5 }, { signal, userActivity: false }),
          ),
          checkReadiness(),
        ]);
        if (signal?.aborted) {
          return;
        }
        setRecentUsers(usersPage.items);
        setTotalUsers(usersPage.total);
        setRecentAudits(auditsPage.items);
        setTotalAudits(auditsPage.total);
        setReadiness(health);
      } catch (err: unknown) {
        if (signal?.aborted || (err instanceof Error && err.name === 'AbortError')) {
          return;
        }
        setError(err instanceof Error ? err.message : 'Không thể tải tổng quan hệ thống.');
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [authorizedRequest],
  );

  useEffect(() => {
    const controller = new AbortController();
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadSummary(controller.signal);
      }
      return undefined;
    });
    return () => controller.abort();
  }, [loadSummary]);

  const activeInSample = recentUsers.filter((u) => u.status === 'ACTIVE').length;
  const lockedInSample = recentUsers.filter((u) => u.status === 'LOCKED').length;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <PageHeader
        title="Tổng quan hệ thống"
        subtitle={`Xin chào ${user?.display_name ?? ''}. Quản lý tài khoản nội bộ, nhật ký kiểm toán và trạng thái kết nối nền tảng.`}
        badges={<Badge variant="primary">ADMIN</Badge>}
        actions={
          <>
            <Link to="/admin/users/new">
              <Button variant="primary">
                <IconPlus />
                <span>Tạo tài khoản mới</span>
              </Button>
            </Link>
            <Link to="/admin/system-health">
              <Button variant="secondary">
                <IconServer />
                <span>Trạng thái hệ thống</span>
              </Button>
            </Link>
          </>
        }
      />

      <div className="tm-grid-cards">
        <Card>
          <CardBody>
            <div className="tm-stat-label">Kết nối hệ thống</div>
            <div className="tm-stat-value">
              {readiness === null ? (
                <Badge variant="neutral">Đang kiểm tra</Badge>
              ) : readiness.state === 'ready' ? (
                <Badge variant="success">Sẵn sàng (HTTP 200)</Badge>
              ) : readiness.state === 'not_ready' ? (
                <Badge variant="warning">Database chưa sẵn sàng</Badge>
              ) : (
                <Badge variant="danger">Không truy cập được</Badge>
              )}
            </div>
            <Link to="/admin/system-health" className="tm-stat-link">
              Chi tiết kết nối →
            </Link>
          </CardBody>
        </Card>

        <Card>
          <CardBody>
            <div className="tm-stat-label">Tổng tài khoản</div>
            <div className="tm-stat-value">{loading ? '...' : totalUsers}</div>
            <div className="tm-stat-hint">
              {loading
                ? 'Đang tải...'
                : `${recentUsers.length} mới nhất: ${activeInSample} ACTIVE, ${lockedInSample} LOCKED`}
            </div>
            <Link to="/admin/users" className="tm-stat-link">
              Xem danh sách tài khoản →
            </Link>
          </CardBody>
        </Card>

        <Card>
          <CardBody>
            <div className="tm-stat-label">Nhật ký kiểm toán (90 ngày)</div>
            <div className="tm-stat-value">{loading ? '...' : `${totalAudits} sự kiện`}</div>
            <div className="tm-stat-hint">Theo dõi xác thực, phân quyền và quản trị.</div>
            <Link to="/admin/audit" className="tm-stat-link">
              Mở nhật ký kiểm toán →
            </Link>
          </CardBody>
        </Card>
      </div>

      {loading ? (
        <LoadingState message="Đang tải dữ liệu quản trị gần đây..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadSummary()} />
      ) : (
        <div className="tm-dashboard-columns">
          <Card>
            <CardHeader
              title="Tài khoản gần đây"
              subtitle="Hiển thị tối đa 5 tài khoản từ trang đầu danh sách."
              actions={
                <Link to="/admin/users">
                  <Button variant="secondary" size="sm">
                    <IconUsers />
                    <span>Quản lý tài khoản</span>
                  </Button>
                </Link>
              }
            />
            <CardBody>
              {recentUsers.length === 0 ? (
                <EmptyState message="Chưa có tài khoản nào." />
              ) : (
                <DataTable headers={['Tên hiển thị', 'Vai trò', 'Trạng thái']}>
                  {recentUsers.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <Link to={`/admin/users/${item.id}`}>{item.display_name}</Link>
                      </td>
                      <td>
                        <Badge variant="neutral">{item.role}</Badge>
                      </td>
                      <td>
                        <Badge variant={item.status === 'ACTIVE' ? 'success' : 'danger'}>
                          {item.status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </DataTable>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="Hoạt động kiểm toán gần đây"
              subtitle="5 sự kiện mới nhất được ghi nhận."
              actions={
                <Link to="/admin/audit">
                  <Button variant="secondary" size="sm">
                    <IconClipboard />
                    <span>Xem tất cả</span>
                  </Button>
                </Link>
              }
            />
            <CardBody>
              {recentAudits.length === 0 ? (
                <EmptyState message="Chưa có nhật ký kiểm toán." />
              ) : (
                <DataTable headers={['Hành động', 'Kết quả', 'Thời điểm']}>
                  {recentAudits.map((log) => (
                    <tr key={log.id}>
                      <td>
                        <span className="tm-mono" style={{ fontSize: 'var(--text-xs)' }}>
                          {log.action}
                        </span>
                      </td>
                      <td>
                        <Badge
                          variant={
                            log.outcome === 'SUCCESS'
                              ? 'success'
                              : log.outcome === 'DENIED'
                                ? 'warning'
                                : 'danger'
                          }
                        >
                          {log.outcome}
                        </Badge>
                      </td>
                      <td>{formatTimestamp(log.timestamp)}</td>
                    </tr>
                  ))}
                </DataTable>
              )}
            </CardBody>
          </Card>
        </div>
      )}
    </div>
  );
}

function ClinicalDashboard({ role }: { role: 'DOCTOR' | 'STAFF' }) {
  const { user, authorizedRequest } = useAuth();
  const [recentCases, setRecentCases] = useState<CaseSummary[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const isDoctor = role === 'DOCTOR';

  const loadRecentCases = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const page = await authorizedRequest((token) =>
          listCases(token, { limit: 5 }, { signal, userActivity: false }),
        );
        if (signal?.aborted) {
          return;
        }
        setRecentCases(page.items);
        setHasMore(Boolean(page.next_cursor));
      } catch (err: unknown) {
        if (signal?.aborted || (err instanceof Error && err.name === 'AbortError')) {
          return;
        }
        setError(formatMedicalRecordError(err));
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [authorizedRequest],
  );

  useEffect(() => {
    const controller = new AbortController();
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadRecentCases(controller.signal);
      }
      return undefined;
    });
    return () => controller.abort();
  }, [loadRecentCases]);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <PageHeader
        title={isDoctor ? 'Không gian làm việc' : 'Tổng quan tiếp nhận'}
        subtitle={
          isDoctor
            ? `Xin chào ${user?.display_name ?? ''}. Truy cập nhanh các ca bệnh bạn phụ trách hoặc được cấp quyền để chuẩn bị hội chẩn.`
            : `Xin chào ${user?.display_name ?? ''}. Tiếp nhận ca bệnh mới, gán bác sĩ phụ trách và tải lên hồ sơ PDF tổng hợp.`
        }
        badges={<Badge variant="primary">{role}</Badge>}
        actions={
          <>
            <Link to="/medical-record/cases">
              <Button variant="secondary">
                <IconClipboard />
                <span>Xem tất cả ca bệnh</span>
              </Button>
            </Link>
            <Button type="button" variant="primary" onClick={() => setCreateOpen(true)}>
              <IconPlus />
              <span>Tạo ca bệnh</span>
            </Button>
          </>
        }
      />

      <Card>
        <CardHeader
          title="Ca bệnh gần đây"
          subtitle={
            isDoctor
              ? 'Hiển thị tối đa 5 ca mới nhất mà bạn phụ trách hoặc được cấp quyền thành viên.'
              : 'Hiển thị tối đa 5 ca mới nhất mà bạn được cấp quyền tiếp nhận.'
          }
          actions={
            hasMore && (
              <Link to="/medical-record/cases">
                <Button variant="ghost" size="sm">
                  Xem toàn bộ danh sách →
                </Button>
              </Link>
            )
          }
        />
        <CardBody>
          {loading ? (
            <LoadingState message="Đang tải danh sách ca bệnh gần đây..." />
          ) : error ? (
            <ErrorState message={error} onRetry={() => void loadRecentCases()} />
          ) : recentCases.length === 0 ? (
            <EmptyState
              message={
                isDoctor
                  ? 'Chưa có ca bệnh nào trong phạm vi truy cập của bạn. Nhấn "Tạo ca bệnh" để bắt đầu.'
                  : 'Chưa có ca bệnh nào được cấp quyền. Nhấn "Tạo ca bệnh" để tiếp nhận và gán bác sĩ phụ trách.'
              }
            />
          ) : (
            <DataTable headers={['Mã ca bệnh', 'Thời điểm tạo', 'Thao tác']}>
              {recentCases.map((item) => (
                <tr key={item.id}>
                  <td>
                    <Link to={`/medical-record/cases/${item.id}`} className="tm-mono">
                      {item.id}
                    </Link>
                  </td>
                  <td>{formatTimestamp(item.created_at)}</td>
                  <td>
                    <Link to={`/medical-record/cases/${item.id}`}>
                      <Button variant="secondary" size="sm">
                        Mở chi tiết
                      </Button>
                    </Link>
                  </td>
                </tr>
              ))}
            </DataTable>
          )}
        </CardBody>
      </Card>

      <CreateCaseDialog open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}

export function DashboardPage() {
  const { user } = useAuth();

  if (user?.role === 'ADMIN') {
    return <AdminDashboard />;
  }
  if (user?.role === 'DOCTOR' || user?.role === 'STAFF') {
    return <ClinicalDashboard role={user.role} />;
  }
  return null;
}
