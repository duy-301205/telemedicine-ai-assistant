import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router';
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
import { useAuth } from '../authentication/useAuth';
import {
  ApiClientError,
  listUsers,
  type Role,
  type UserPage,
  type UserStatus,
} from './apiClientProxy';

function formatListError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code === 'ACCESS_DENIED') {
      return 'Bạn không có quyền xem danh sách tài khoản.';
    }
    if (
      error.category === 'unavailable' ||
      error.category === 'network' ||
      error.category === 'timeout'
    ) {
      return 'Không thể tải danh sách tài khoản do lỗi kết nối hoặc dịch vụ tạm ngưng.';
    }
    return error.message;
  }
  return 'Đã xảy ra lỗi khi tải danh sách tài khoản.';
}

export function UsersListPage() {
  const { status, authorizedRequest } = useAuth();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [data, setData] = useState<UserPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [roleFilter, setRoleFilter] = useState<'ALL' | Role>('ALL');
  const [statusFilter, setStatusFilter] = useState<'ALL' | UserStatus>('ALL');

  const loadUsers = useCallback(
    async (targetPage: number, targetPageSize: number) => {
      setLoading(true);
      setErrorMessage(null);
      try {
        const result = await authorizedRequest((token) =>
          listUsers(token, { page: targetPage, page_size: targetPageSize }, { userActivity: true }),
        );
        setData(result);
      } catch (error: unknown) {
        setErrorMessage(formatListError(error));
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
        return loadUsers(page, pageSize);
      }
      return undefined;
    });
    return () => {
      cancelled = true;
    };
  }, [status, loadUsers, page, pageSize]);

  const filteredItems = useMemo(() => {
    if (!data) {
      return [];
    }
    const query = searchTerm.trim().toLowerCase();
    return data.items.filter((item) => {
      if (roleFilter !== 'ALL' && item.role !== roleFilter) {
        return false;
      }
      if (statusFilter !== 'ALL' && item.status !== statusFilter) {
        return false;
      }
      if (query) {
        return (
          item.email.toLowerCase().includes(query) ||
          item.display_name.toLowerCase().includes(query)
        );
      }
      return true;
    });
  }, [data, searchTerm, roleFilter, statusFilter]);

  return (
    <Card>
      <CardHeader
        title="Quản lý tài khoản"
        subtitle="Danh sách tài khoản nội bộ (sắp xếp theo email tăng dần)."
        actions={
          <Link to="/admin/users/new" className="tm-btn tm-btn--primary tm-btn--md">
            Tạo tài khoản mới
          </Link>
        }
      />
      <CardBody>
        <div className="tm-toolbar">
          <span className="tm-toolbar__label">Lọc trên trang hiện tại:</span>
          <input
            type="search"
            className="tm-input tm-toolbar__control"
            aria-label="Tìm theo email hoặc tên hiển thị"
            placeholder="Lọc trên trang theo email hoặc tên..."
            value={searchTerm}
            onChange={(event) => setSearchTerm(event.target.value)}
          />
          <select
            className="tm-select tm-toolbar__control--compact"
            aria-label="Lọc theo vai trò"
            value={roleFilter}
            onChange={(event) => setRoleFilter(event.target.value as 'ALL' | Role)}
          >
            <option value="ALL">Tất cả vai trò</option>
            <option value="ADMIN">ADMIN</option>
            <option value="DOCTOR">DOCTOR</option>
            <option value="STAFF">STAFF</option>
          </select>
          <select
            className="tm-select tm-toolbar__control--compact"
            aria-label="Lọc theo trạng thái"
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value as 'ALL' | UserStatus)}
          >
            <option value="ALL">Tất cả trạng thái</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="LOCKED">LOCKED</option>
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

        {loading && <LoadingState message="Đang tải danh sách tài khoản..." />}

        {errorMessage && (
          <ErrorState message={errorMessage} onRetry={() => void loadUsers(page, pageSize)} />
        )}

        {!loading && !errorMessage && filteredItems.length === 0 && (
          <EmptyState message="Không có tài khoản nào phù hợp." />
        )}

        {!loading && !errorMessage && filteredItems.length > 0 && (
          <DataTable
            headers={['Email', 'Tên hiển thị', 'Vai trò', 'Trạng thái', 'Đổi mật khẩu', 'Thao tác']}
          >
            {filteredItems.map((item) => (
              <tr key={item.id}>
                <td>{item.email}</td>
                <td>{item.display_name}</td>
                <td>
                  <Badge variant={item.role === 'ADMIN' ? 'primary' : 'neutral'}>{item.role}</Badge>
                </td>
                <td>
                  <Badge variant={item.status === 'ACTIVE' ? 'success' : 'danger'}>
                    {item.status}
                  </Badge>
                </td>
                <td>
                  <Badge variant={item.must_change_password ? 'warning' : 'neutral'}>
                    {item.must_change_password ? 'Bắt buộc' : 'Không'}
                  </Badge>
                </td>
                <td>
                  <Link
                    to={`/admin/users/${item.id}`}
                    className="tm-btn tm-btn--secondary tm-btn--sm"
                  >
                    Chi tiết
                  </Link>
                </td>
              </tr>
            ))}
          </DataTable>
        )}

        {data && (
          <Pagination
            page={data.page}
            pageSize={data.page_size}
            total={data.total}
            itemLabel="tài khoản"
            loading={loading}
            onPageChange={setPage}
          />
        )}
      </CardBody>
    </Card>
  );
}
