import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router';
import {
  ApiClientError,
  listUsers,
  type Role,
  type UserPage,
  type UserStatus,
} from './apiClientProxy';
import { useAuth } from '../authentication/useAuth';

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
      <header
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '1rem',
          marginBottom: '1.25rem',
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: '1.375rem' }}>Quản lý tài khoản</h1>
          <p style={{ margin: '0.25rem 0 0', color: '#475569', fontSize: '0.9rem' }}>
            Danh sách tài khoản nội bộ (sắp xếp theo email tăng dần).
          </p>
        </div>
        <Link
          to="/admin/users/new"
          style={{
            padding: '0.55rem 1rem',
            borderRadius: '0.5rem',
            backgroundColor: '#0f172a',
            color: '#ffffff',
            textDecoration: 'none',
            fontWeight: 600,
            fontSize: '0.9rem',
          }}
        >
          Tạo tài khoản mới
        </Link>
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
        <input
          type="search"
          aria-label="Tìm theo email hoặc tên hiển thị"
          placeholder="Lọc trên trang theo email hoặc tên..."
          value={searchTerm}
          onChange={(event) => setSearchTerm(event.target.value)}
          style={{
            flex: '1 1 14rem',
            padding: '0.5rem 0.75rem',
            borderRadius: '0.4rem',
            border: '1px solid #cbd5e1',
          }}
        />
        <select
          aria-label="Lọc theo vai trò"
          value={roleFilter}
          onChange={(event) => setRoleFilter(event.target.value as 'ALL' | Role)}
          style={{ padding: '0.5rem', borderRadius: '0.4rem', border: '1px solid #cbd5e1' }}
        >
          <option value="ALL">Tất cả vai trò</option>
          <option value="ADMIN">ADMIN</option>
          <option value="DOCTOR">DOCTOR</option>
          <option value="STAFF">STAFF</option>
        </select>
        <select
          aria-label="Lọc theo trạng thái"
          value={statusFilter}
          onChange={(event) => setStatusFilter(event.target.value as 'ALL' | UserStatus)}
          style={{ padding: '0.5rem', borderRadius: '0.4rem', border: '1px solid #cbd5e1' }}
        >
          <option value="ALL">Tất cả trạng thái</option>
          <option value="ACTIVE">ACTIVE</option>
          <option value="LOCKED">LOCKED</option>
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
          Đang tải danh sách tài khoản...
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
          <button type="button" onClick={() => void loadUsers(page, pageSize)}>
            Thử lại
          </button>
        </div>
      )}

      {!loading && !errorMessage && filteredItems.length === 0 && (
        <p style={{ color: '#475569', padding: '1rem 0' }}>Không có tài khoản nào phù hợp.</p>
      )}

      {!loading && !errorMessage && filteredItems.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.9rem' }}>
            <thead>
              <tr style={{ borderBottom: '2px solid #e2e8f0', textAlign: 'left' }}>
                <th style={{ padding: '0.65rem 0.5rem' }}>Email</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Tên hiển thị</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Vai trò</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Trạng thái</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Đổi mật khẩu</th>
                <th style={{ padding: '0.65rem 0.5rem' }}>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {filteredItems.map((item) => (
                <tr key={item.id} style={{ borderBottom: '1px solid #e2e8f0' }}>
                  <td style={{ padding: '0.65rem 0.5rem' }}>{item.email}</td>
                  <td style={{ padding: '0.65rem 0.5rem' }}>{item.display_name}</td>
                  <td style={{ padding: '0.65rem 0.5rem', fontWeight: 600 }}>{item.role}</td>
                  <td style={{ padding: '0.65rem 0.5rem' }}>
                    <span
                      style={{
                        padding: '0.2rem 0.5rem',
                        borderRadius: '9999px',
                        fontSize: '0.75rem',
                        fontWeight: 600,
                        backgroundColor: item.status === 'ACTIVE' ? '#dcfce7' : '#fee2e2',
                        color: item.status === 'ACTIVE' ? '#166534' : '#991b1b',
                      }}
                    >
                      {item.status}
                    </span>
                  </td>
                  <td style={{ padding: '0.65rem 0.5rem' }}>
                    {item.must_change_password ? 'Bắt buộc' : 'Không'}
                  </td>
                  <td style={{ padding: '0.65rem 0.5rem' }}>
                    <Link to={`/admin/users/${item.id}`}>Chi tiết</Link>
                  </td>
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
            Trang {data.page} / {totalPages} (Tổng {data.total} tài khoản)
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
