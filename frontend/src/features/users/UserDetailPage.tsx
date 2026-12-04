import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  CardFooter,
  CardHeader,
  ConfirmationDialog,
  Input,
  LoadingState,
  Select,
} from '../../components/ui';
import { useAuth } from '../authentication/useAuth';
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
      setPendingAction(null);
      setErrorMessage(formatUserMutationError(error));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <Card>
        <CardBody>
          <LoadingState message="Đang tải thông tin tài khoản..." />
        </CardBody>
      </Card>
    );
  }

  if (!targetUser) {
    return (
      <Card>
        <CardBody>
          <div style={{ marginBottom: '1rem' }}>
            <Link to="/admin/users">← Quay lại danh sách</Link>
          </div>
          {errorMessage && (
            <Alert variant="danger" role="alert">
              {errorMessage}
            </Alert>
          )}
        </CardBody>
      </Card>
    );
  }

  return (
    <div style={{ maxWidth: '42rem' }}>
      <div style={{ marginBottom: '1rem' }}>
        <Link to="/admin/users" style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
          ← Quay lại danh sách
        </Link>
      </div>

      <Card>
        <CardHeader
          title="Chi tiết tài khoản"
          subtitle={targetUser.email}
          actions={
            <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
              <Badge variant={targetUser.status === 'ACTIVE' ? 'success' : 'danger'}>
                Trạng thái: {targetUser.status}
              </Badge>
              {targetUser.must_change_password && (
                <Badge variant="warning">Phải đổi mật khẩu</Badge>
              )}
            </div>
          }
        />

        <CardBody>
          {errorMessage && (
            <Alert variant="danger" role="alert">
              {errorMessage}
            </Alert>
          )}

          {successMessage && (
            <Alert variant="success" role="status">
              {successMessage}
            </Alert>
          )}

          <form onSubmit={handleUpdateSubmit} noValidate>
            <Input
              id="detail-display-name"
              label="Tên hiển thị"
              type="text"
              maxLength={120}
              required
              disabled={submitting}
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
            />

            <Select
              id="detail-role"
              label="Vai trò"
              disabled={submitting}
              value={role}
              onChange={(event) => setRole(event.target.value as Role)}
            >
              <option value="ADMIN">ADMIN</option>
              <option value="DOCTOR">DOCTOR</option>
              <option value="STAFF">STAFF</option>
            </Select>

            <Button type="submit" variant="primary" disabled={submitting}>
              {submitting ? 'Đang lưu...' : 'Lưu thay đổi'}
            </Button>
          </form>
        </CardBody>

        <CardFooter>
          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
            {targetUser.status === 'ACTIVE' ? (
              <Button
                variant="danger"
                disabled={submitting}
                onClick={() => setPendingAction('lock')}
              >
                Khóa tài khoản
              </Button>
            ) : (
              <Button
                variant="secondary"
                disabled={submitting}
                onClick={() => setPendingAction('unlock')}
              >
                Mở khóa tài khoản
              </Button>
            )}

            <Button
              variant="secondary"
              disabled={submitting}
              onClick={() => {
                setShowResetDialog(true);
                setErrorMessage(null);
                setSuccessMessage(null);
              }}
            >
              Đặt lại mật khẩu
            </Button>
          </div>
        </CardFooter>
      </Card>

      {pendingAction && (
        <ConfirmationDialog
          title="Xác nhận thao tác tài khoản"
          ariaLabel="Xác nhận thao tác tài khoản"
          destructive={pendingAction === 'lock'}
          loading={submitting}
          message={
            pendingAction === 'update-role'
              ? 'Xác nhận đổi vai trò? Mọi phiên đăng nhập hiện tại của tài khoản này sẽ bị thu hồi.'
              : pendingAction === 'lock'
                ? 'Xác nhận khóa tài khoản? Mọi phiên đăng nhập hiện tại của tài khoản này sẽ bị thu hồi.'
                : 'Xác nhận mở khóa tài khoản này?'
          }
          onConfirm={() => {
            if (pendingAction === 'update-role') {
              void executeUpdate();
            } else {
              void executeLockToggle(pendingAction);
            }
          }}
          onCancel={() => setPendingAction(null)}
        />
      )}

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
    </div>
  );
}
