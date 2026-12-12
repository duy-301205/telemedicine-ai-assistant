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
import {
  formatMedicalRecordError,
  getCaseSummary,
  isDoctorCaseCounts,
  isStaffCaseCounts,
  listCases,
  type CaseDashboardSummary,
  type CaseSummary,
} from '../medical-record/apiClient';
import { CaseStatusBadges } from '../medical-record/CaseStatusBadges';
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
    <div className="tm-dashboard">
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
  const [summary, setSummary] = useState<CaseDashboardSummary | null>(null);
  const [searchInput, setSearchInput] = useState('');
  const [caseCodeFilter, setCaseCodeFilter] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  const isDoctor = role === 'DOCTOR';

  const loadRecentCases = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const [page, summaryData] = await Promise.all([
          authorizedRequest((token) =>
            listCases(
              token,
              { limit: 5, caseCode: caseCodeFilter || undefined },
              { signal, userActivity: false },
            ),
          ),
          authorizedRequest((token) => getCaseSummary(token, { signal, userActivity: false })),
        ]);
        if (signal?.aborted) {
          return;
        }
        setRecentCases(page.items);
        setSummary(summaryData);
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
    [authorizedRequest, caseCodeFilter],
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

  const doctorCounts = summary && isDoctorCaseCounts(summary) ? summary : null;
  const staffCounts = summary && isStaffCaseCounts(summary) ? summary : null;

  return (
    <div className="tm-dashboard">
      <PageHeader
        title={isDoctor ? 'Không gian làm việc' : 'Tổng quan tiếp nhận'}
        subtitle={
          isDoctor
            ? `Xin chào ${user?.display_name ?? ''}. Theo dõi ca bệnh, duyệt báo cáo và chuẩn bị hội chẩn.`
            : `Xin chào ${user?.display_name ?? ''}. Tiếp nhận ca bệnh mới, gán bác sĩ phụ trách và tải lên hồ sơ.`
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

      {isDoctor ? (
        <div className="tm-grid-cards">
          <Card>
            <CardBody>
              <div className="tm-stat-label">Tổng ca truy cập</div>
              <div className="tm-stat-value">
                {loading ? '...' : (doctorCounts?.total_cases ?? 0)}
              </div>
              <div className="tm-stat-hint">
                {loading
                  ? 'Đang tải...'
                  : `${doctorCounts?.responsible_cases ?? 0} ca phụ trách chính`}
              </div>
            </CardBody>
          </Card>
          <Card>
            <CardBody>
              <div className="tm-stat-label">Chờ duyệt xác nhận</div>
              <div className="tm-stat-value">
                {loading ? '...' : (doctorCounts?.pending_confirmation_cases ?? 0)}
              </div>
              <div className="tm-stat-hint">Có bản AI sơ bộ chưa xác nhận</div>
            </CardBody>
          </Card>
          <Card>
            <CardBody>
              <div className="tm-stat-label">Đang hội chẩn</div>
              <div className="tm-stat-value">
                {loading ? '...' : (doctorCounts?.active_consultation_cases ?? 0)}
              </div>
              <div className="tm-stat-hint">Phiên đang chuẩn bị hoặc đang mở</div>
            </CardBody>
          </Card>
          <Card>
            <CardBody>
              <div className="tm-stat-label">Hoàn tất hội chẩn</div>
              <div className="tm-stat-value">
                {loading ? '...' : (doctorCounts?.completed_consultation_cases ?? 0)}
              </div>
              <div className="tm-stat-hint">Ca đã có phiên hoàn tất</div>
            </CardBody>
          </Card>
        </div>
      ) : (
        <div className="tm-grid-cards">
          <Card>
            <CardBody>
              <div className="tm-stat-label">Tổng ca tiếp nhận</div>
              <div className="tm-stat-value">
                {loading ? '...' : (staffCounts?.total_cases ?? 0)}
              </div>
              <div className="tm-stat-hint">Trong phạm vi được cấp quyền</div>
            </CardBody>
          </Card>
          <Card>
            <CardBody>
              <div className="tm-stat-label">Thiếu hồ sơ PDF</div>
              <div className="tm-stat-value">
                {loading ? '...' : (staffCounts?.missing_document_cases ?? 0)}
              </div>
              <div className="tm-stat-hint">Cần tải lên bệnh án PDF</div>
            </CardBody>
          </Card>
          <Card>
            <CardBody>
              <div className="tm-stat-label">Thiếu ảnh X-quang</div>
              <div className="tm-stat-value">
                {loading ? '...' : (staffCounts?.missing_xray_cases ?? 0)}
              </div>
              <div className="tm-stat-hint">Cần tải lên ảnh X-quang ngực</div>
            </CardBody>
          </Card>
          <Card>
            <CardBody>
              <div className="tm-stat-label">Đang có hội chẩn</div>
              <div className="tm-stat-value">
                {loading ? '...' : (staffCounts?.active_consultation_cases ?? 0)}
              </div>
              <div className="tm-stat-hint">Phiên đang chuẩn bị hoặc đang mở</div>
            </CardBody>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader
          title="Ca bệnh gần đây"
          subtitle={
            isDoctor
              ? 'Các ca mới nhất mà bạn phụ trách hoặc được cấp quyền thành viên.'
              : 'Các ca mới nhất trong phạm vi tiếp nhận.'
          }
          actions={
            <form
              className="tm-page-header__actions"
              role="search"
              aria-label="Tìm nhanh ca bệnh"
              onSubmit={(event) => {
                event.preventDefault();
                setCaseCodeFilter(searchInput.trim().toUpperCase());
              }}
            >
              <input
                type="search"
                className="tm-input"
                aria-label="Tìm theo mã ca"
                placeholder="Tìm mã ca (MC001)"
                value={searchInput}
                maxLength={21}
                onChange={(event) => setSearchInput(event.target.value)}
                style={{ width: '11rem', minHeight: '2.1rem' }}
              />
              <Button type="submit" variant="secondary" size="sm" disabled={loading}>
                Tìm
              </Button>
              {caseCodeFilter && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={loading}
                  onClick={() => {
                    setSearchInput('');
                    setCaseCodeFilter('');
                  }}
                >
                  Xóa
                </Button>
              )}
            </form>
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
                caseCodeFilter
                  ? 'Không tìm thấy ca bệnh với mã này.'
                  : isDoctor
                    ? 'Chưa có ca bệnh nào trong phạm vi truy cập của bạn. Nhấn "Tạo ca bệnh" để bắt đầu.'
                    : 'Chưa có ca bệnh nào được cấp quyền. Nhấn "Tạo ca bệnh" để tiếp nhận và gán bác sĩ phụ trách.'
              }
            />
          ) : (
            <DataTable headers={['Mã ca bệnh', 'Trạng thái', 'Thời điểm tạo', 'Thao tác']}>
              {recentCases.map((item) => (
                <tr key={item.id}>
                  <td>
                    <Link to={`/medical-record/cases/${item.id}`} className="tm-mono">
                      {item.case_code ?? item.id}
                    </Link>
                  </td>
                  <td>
                    <CaseStatusBadges item={item} />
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
