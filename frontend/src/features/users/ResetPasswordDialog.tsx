import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { ApiClientError, resetUserPassword, type User } from './apiClientProxy';
import { useAuth } from '../authentication/useAuth';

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
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Đặt lại mật khẩu tài khoản"
      style={{
        marginTop: '1rem',
        marginBottom: '1rem',
        padding: '1.25rem',
        borderRadius: '0.5rem',
        border: '1px solid #cbd5e1',
        backgroundColor: '#f8fafc',
      }}
    >
      <h2 style={{ margin: '0 0 0.5rem', fontSize: '1.1rem' }}>
        Đặt lại mật khẩu cho {targetUser.email}
      </h2>
      <p style={{ margin: '0 0 1rem', color: '#475569', fontSize: '0.875rem' }}>
        Thao tác này sẽ thu hồi toàn bộ phiên hiện tại của tài khoản và yêu cầu đổi mật khẩu ở lần
        đăng nhập tiếp theo.
        {isSelfReset && ' Vì đây là tài khoản của chính bạn, phiên hiện tại cũng sẽ kết thúc.'}
      </p>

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

      <form onSubmit={handleSubmit} noValidate>
        <div style={{ marginBottom: '1rem' }}>
          <label
            htmlFor="reset-temporary-password"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Mật khẩu tạm thời mới (8–128 ký tự)
          </label>
          <input
            id="reset-temporary-password"
            type="password"
            autoComplete="new-password"
            required
            disabled={submitting}
            value={temporaryPassword}
            onChange={(event) => setTemporaryPassword(event.target.value)}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '0.55rem 0.75rem',
              borderRadius: '0.4rem',
              border: '1px solid #cbd5e1',
            }}
          />
        </div>

        <div style={{ display: 'flex', gap: '0.5rem' }}>
          <button
            type="submit"
            disabled={submitting}
            style={{
              padding: '0.55rem 1rem',
              borderRadius: '0.4rem',
              border: 'none',
              backgroundColor: submitting ? '#94a3b8' : '#0f172a',
              color: '#ffffff',
              fontWeight: 600,
              cursor: submitting ? 'not-allowed' : 'pointer',
            }}
          >
            {submitting ? 'Đang đặt lại...' : 'Xác nhận đặt lại'}
          </button>
          <button type="button" disabled={submitting} onClick={onClose}>
            Hủy
          </button>
        </div>
      </form>
    </div>
  );
}
