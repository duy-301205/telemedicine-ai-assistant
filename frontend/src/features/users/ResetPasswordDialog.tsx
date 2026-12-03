import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { Alert, Button, Modal, PasswordInput } from '../../components/ui';
import { useAuth } from '../authentication/useAuth';
import { ApiClientError, resetUserPassword, type User } from './apiClientProxy';

export interface ResetPasswordDialogProps {
  targetUser: User;
  onClose: () => void;
  onSuccess: () => void;
}

function formatResetError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code === 'PASSWORD_WEAK') {
      return 'Mật khẩu tạm thời quá phổ biến hoặc dễ đoán. Vui lòng chọn mật khẩu khác.';
    }
    if (error.code === 'VALIDATION_ERROR') {
      return 'Mật khẩu tạm thời phải từ 8 đến 128 ký tự.';
    }
    if (error.code === 'USER_NOT_FOUND') {
      return 'Không tìm thấy tài khoản.';
    }
    if (error.code === 'ACCESS_DENIED' || error.code === 'CSRF_REJECTED') {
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
  return 'Đã xảy ra lỗi khi đặt lại mật khẩu.';
}

export function ResetPasswordDialog({ targetUser, onClose, onSuccess }: ResetPasswordDialogProps) {
  const { user: currentUser, authorizedRequest, clearLocalSession } = useAuth();
  const navigate = useNavigate();

  const [temporaryPassword, setTemporaryPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const isSelfReset = currentUser?.id === targetUser.id;

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) {
      return;
    }

    // Preserve raw temporaryPassword string without trimming or normalizing.
    if (temporaryPassword.length < 8 || temporaryPassword.length > 128) {
      setErrorMessage('Mật khẩu tạm thời phải có độ dài từ 8 đến 128 ký tự.');
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);
    try {
      await authorizedRequest((token) =>
        resetUserPassword(
          token,
          targetUser.id,
          { temporary_password: temporaryPassword },
          { userActivity: true },
        ),
      );
      if (isSelfReset) {
        clearLocalSession({
          broadcastRevoked: true,
          warning:
            'Mật khẩu của bạn đã được đặt lại. Mọi phiên đã bị thu hồi; vui lòng đăng nhập lại bằng mật khẩu tạm thời mới.',
        });
        navigate('/login', { replace: true });
        return;
      }
      onSuccess();
    } catch (error: unknown) {
      setErrorMessage(formatResetError(error));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      title={`Đặt lại mật khẩu cho ${targetUser.email}`}
      ariaLabel="Đặt lại mật khẩu tài khoản"
      onClose={onClose}
      disabled={submitting}
    >
      <p
        style={{
          margin: '0 0 1rem',
          color: 'var(--color-text-muted)',
          fontSize: 'var(--text-sm)',
        }}
      >
        Thao tác này sẽ thu hồi toàn bộ phiên hiện tại của tài khoản và yêu cầu đổi mật khẩu ở lần
        đăng nhập tiếp theo.
        {isSelfReset && ' Vì đây là tài khoản của chính bạn, phiên hiện tại cũng sẽ kết thúc.'}
      </p>

      {errorMessage && (
        <Alert variant="danger" role="alert">
          {errorMessage}
        </Alert>
      )}

      <form onSubmit={handleSubmit} noValidate>
        <PasswordInput
          id="reset-temporary-password"
          label="Mật khẩu tạm thời mới (8–128 ký tự)"
          autoComplete="new-password"
          required
          disabled={submitting}
          value={temporaryPassword}
          onChange={(event) => setTemporaryPassword(event.target.value)}
        />

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
          <Button variant="secondary" disabled={submitting} onClick={onClose}>
            Hủy
          </Button>
          <Button type="submit" variant="primary" disabled={submitting}>
            {submitting ? 'Đang đặt lại...' : 'Xác nhận đặt lại'}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
