import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import {
  ApiClientError,
  getUser,
  lockUser,
  unlockUser,
  updateUser,
  type Role,
  type User,
} from './apiClientProxy';
import { ResetPasswordDialog } from './ResetPasswordDialog';
import { useAuth } from '../authentication/useAuth';

function formatUserMutationError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code === 'LAST_ACTIVE_ADMIN') {
      return 'Không thể khóa hoặc hạ vai trò ADMIN hoạt động cuối cùng.';
    }
    if (error.code === 'USER_NOT_FOUND') {
      return 'Không tìm thấy tài khoản.';
    }
    if (error.code === 'VALIDATION_ERROR') {
      return 'Dữ liệu cập nhật không hợp lệ.';
    }
    if (error.code === 'ACCESS_DENIED') {
      return 'Bạn không có quyền thực hiện thao tác này.';
    }
    if (
      error.category === 'unavailable' ||
      error.category === 'network' ||
      error.category === 'timeout'
    ) {
      return 'Dịch vụ tạm thời không khả dụng. Vui lòng thử lại sau.';
    }
    return error.message;
  }
  return 'Đã xảy ra lỗi khi xử lý yêu cầu.';
}

export function UserDetailPage() {
  const { userId } = useParams<{ userId: string }>();
  const { status, user: currentUser, authorizedRequest, clearLocalSession } = useAuth();
  const navigate = useNavigate();

  const [targetUser, setTargetUser] = useState<User | null>(null);
  const [displayName, setDisplayName] = useState('');
  const [role, setRole] = useState<Role>('STAFF');
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<null | 'update-role' | 'lock' | 'unlock'>(
    null,
  );
  const [showResetDialog, setShowResetDialog] = useState(false);

  const loadUser = useCallback(async () => {
    if (!userId) {
      setErrorMessage('Thiếu mã tài khoản.');
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrorMessage(null);
    try {
      const loaded = await authorizedRequest((token) =>
        getUser(token, userId, { userActivity: true }),
      );
      setTargetUser(loaded);
      setDisplayName(loaded.display_name);
      setRole(loaded.role);
    } catch (error: unknown) {
      setErrorMessage(formatUserMutationError(error));
    } finally {
      setLoading(false);
    }
  }, [userId, authorizedRequest]);

  useEffect(() => {
    if (status !== 'authenticated') {
      return;
    }
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) {
        return loadUser();
      }
      return undefined;
    });
    return () => {
      cancelled = true;
    };
  }, [status, loadUser]);

  const executeUpdate = async () => {
    if (!targetUser || !userId) {
      return;
    }
    const trimmedName = displayName.trim();
    if (!trimmedName) {
      setErrorMessage('Tên hiển thị không được để trống.');
      return;
    }

    const payload: { display_name?: string; role?: Role } = {};
    if (trimmedName !== targetUser.display_name) {
      payload.display_name = trimmedName;
    }
    if (role !== targetUser.role) {
      payload.role = role;
    }
    if (Object.keys(payload).length === 0) {
      setSuccessMessage('Không có thay đổi nào cần lưu.');
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const updated = await authorizedRequest((token) =>
        updateUser(token, userId, payload, { userActivity: true }),
      );
      setPendingAction(null);
      if (currentUser && updated.id === currentUser.id && updated.role !== 'ADMIN') {
        clearLocalSession({
          broadcastRevoked: true,
          warning: 'Vai trò tài khoản của bạn đã thay đổi. Vui lòng đăng nhập lại.',
        });
        navigate('/login', { replace: true });
        return;
      }
      setTargetUser(updated);
      setDisplayName(updated.display_name);
      setRole(updated.role);
      setSuccessMessage('Đã cập nhật thông tin tài khoản.');
    } catch (error: unknown) {
      setErrorMessage(formatUserMutationError(error));
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpdateSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting || !targetUser) {
      return;
    }
    if (role !== targetUser.role) {
      setPendingAction('update-role');
      return;
    }
    void executeUpdate();
  };

  const executeLockToggle = async (action: 'lock' | 'unlock') => {
    if (!userId) {
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const updated = await authorizedRequest((token) =>
        action === 'lock'
          ? lockUser(token, userId, { userActivity: true })
          : unlockUser(token, userId, { userActivity: true }),
      );
      setPendingAction(null);
      if (action === 'lock' && currentUser && updated.id === currentUser.id) {
        clearLocalSession({
          broadcastRevoked: true,
          warning: 'Tài khoản của bạn đã bị khóa. Phiên hiện tại đã kết thúc.',
        });
        navigate('/login', { replace: true });
        return;
      }
      setTargetUser(updated);
      setSuccessMessage(
        action === 'lock' ? 'Đã khóa tài khoản và thu hồi mọi phiên.' : 'Đã mở khóa tài khoản.',
      );
    } catch (error: unknown) {
      setErrorMessage(formatUserMutationError(error));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <section style={{ padding: '1.5rem', backgroundColor: '#ffffff', borderRadius: '0.75rem' }}>
        <p role="status">Đang tải thông tin tài khoản...</p>
      </section>
    );
  }

  if (!targetUser) {
    return (
      <section style={{ padding: '1.5rem', backgroundColor: '#ffffff', borderRadius: '0.75rem' }}>
        <Link to="/admin/users">← Quay lại danh sách</Link>
        {errorMessage && (
          <div role="alert" style={{ marginTop: '1rem', color: '#991b1b' }}>
            {errorMessage}
          </div>
        )}
      </section>
    );
  }

  return (
    <section
      style={{
        maxWidth: '38rem',
        backgroundColor: '#ffffff',
        border: '1px solid #cbd5e1',
        borderRadius: '0.75rem',
        padding: '1.5rem',
      }}
    >
      <header style={{ marginBottom: '1.25rem' }}>
        <Link to="/admin/users" style={{ fontSize: '0.875rem' }}>
          ← Quay lại danh sách
        </Link>
        <h1 style={{ margin: '0.5rem 0 0', fontSize: '1.375rem' }}>Chi tiết tài khoản</h1>
        <p style={{ margin: '0.25rem 0 0', color: '#475569', fontSize: '0.9rem' }}>
          {targetUser.email} · Trạng thái: <strong>{targetUser.status}</strong>
        </p>
      </header>

      {errorMessage && (
        <div
          role="alert"
          style={{
            marginBottom: '1rem',
            padding: '0.75rem',
            borderRadius: '0.5rem',
            border: '1px solid #fca5a5',
            backgroundColor: '#fef2f2',
            color: '#991b1b',
            fontSize: '0.875rem',
          }}
        >
          {errorMessage}
        </div>
      )}

      {successMessage && (
        <div
          role="status"
          style={{
            marginBottom: '1rem',
            padding: '0.75rem',
            borderRadius: '0.5rem',
            border: '1px solid #86efac',
            backgroundColor: '#f0fdf4',
            color: '#166534',
            fontSize: '0.875rem',
          }}
        >
          {successMessage}
        </div>
      )}

      {pendingAction && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Xác nhận thao tác tài khoản"
          style={{
            marginBottom: '1rem',
            padding: '1rem',
            borderRadius: '0.5rem',
            border: '1px solid #fcd34d',
            backgroundColor: '#fffbeb',
          }}
        >
          <p style={{ margin: '0 0 0.75rem', fontWeight: 600 }}>
            {pendingAction === 'update-role' &&
              'Xác nhận đổi vai trò? Mọi phiên đăng nhập hiện tại của tài khoản này sẽ bị thu hồi.'}
            {pendingAction === 'lock' &&
              'Xác nhận khóa tài khoản? Mọi phiên đăng nhập hiện tại của tài khoản này sẽ bị thu hồi.'}
            {pendingAction === 'unlock' && 'Xác nhận mở khóa tài khoản này?'}
          </p>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button
              type="button"
              disabled={submitting}
              onClick={() => {
                if (pendingAction === 'update-role') {
                  void executeUpdate();
                } else {
                  void executeLockToggle(pendingAction);
                }
              }}
            >
              Xác nhận
            </button>
            <button type="button" disabled={submitting} onClick={() => setPendingAction(null)}>
              Hủy
            </button>
          </div>
        </div>
      )}

      <form onSubmit={handleUpdateSubmit} noValidate style={{ marginBottom: '1.5rem' }}>
        <div style={{ marginBottom: '1rem' }}>
          <label
            htmlFor="detail-display-name"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Tên hiển thị
          </label>
          <input
            id="detail-display-name"
            type="text"
            required
            maxLength={120}
            disabled={submitting}
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '0.55rem 0.75rem',
              borderRadius: '0.4rem',
              border: '1px solid #cbd5e1',
            }}
          />
        </div>

        <div style={{ marginBottom: '1rem' }}>
          <label
            htmlFor="detail-role"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Vai trò
          </label>
          <select
            id="detail-role"
            disabled={submitting}
            value={role}
            onChange={(event) => setRole(event.target.value as Role)}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '0.55rem 0.75rem',
              borderRadius: '0.4rem',
              border: '1px solid #cbd5e1',
            }}
          >
            <option value="ADMIN">ADMIN</option>
            <option value="DOCTOR">DOCTOR</option>
            <option value="STAFF">STAFF</option>
          </select>
        </div>

        <button
          type="submit"
          disabled={submitting}
          style={{
            padding: '0.6rem 1.1rem',
            borderRadius: '0.5rem',
            border: 'none',
            backgroundColor: submitting ? '#94a3b8' : '#0f172a',
            color: '#ffffff',
            fontWeight: 600,
            cursor: submitting ? 'not-allowed' : 'pointer',
          }}
        >
          {submitting ? 'Đang lưu...' : 'Lưu thay đổi'}
        </button>
      </form>

      <div
        style={{
          borderTop: '1px solid #e2e8f0',
          paddingTop: '1rem',
          display: 'flex',
          gap: '0.75rem',
          flexWrap: 'wrap',
        }}
      >
        {targetUser.status === 'ACTIVE' ? (
          <button
            type="button"
            disabled={submitting}
            onClick={() => setPendingAction('lock')}
            style={{
              padding: '0.55rem 1rem',
              borderRadius: '0.4rem',
              border: '1px solid #fca5a5',
              backgroundColor: '#fef2f2',
              color: '#991b1b',
              fontWeight: 600,
              cursor: submitting ? 'not-allowed' : 'pointer',
            }}
          >
            Khóa tài khoản
          </button>
        ) : (
          <button
            type="button"
            disabled={submitting}
            onClick={() => setPendingAction('unlock')}
            style={{
              padding: '0.55rem 1rem',
              borderRadius: '0.4rem',
              border: '1px solid #86efac',
              backgroundColor: '#f0fdf4',
              color: '#166534',
              fontWeight: 600,
              cursor: submitting ? 'not-allowed' : 'pointer',
            }}
          >
            Mở khóa tài khoản
          </button>
        )}

        <button
          type="button"
          disabled={submitting}
          onClick={() => {
            setShowResetDialog(true);
            setErrorMessage(null);
            setSuccessMessage(null);
          }}
          style={{
            padding: '0.55rem 1rem',
            borderRadius: '0.4rem',
            border: '1px solid #cbd5e1',
            backgroundColor: '#ffffff',
            color: '#0f172a',
            fontWeight: 600,
            cursor: submitting ? 'not-allowed' : 'pointer',
          }}
        >
          Đặt lại mật khẩu
        </button>
      </div>

      {showResetDialog && (
        <ResetPasswordDialog
          targetUser={targetUser}
          onClose={() => setShowResetDialog(false)}
          onSuccess={() => {
            setShowResetDialog(false);
            setSuccessMessage('Đã đặt lại mật khẩu tạm thời và thu hồi mọi phiên của tài khoản.');
          }}
        />
      )}
    </section>
  );
}
