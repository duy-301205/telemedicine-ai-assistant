import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { ApiClientError, changeOwnPassword } from './apiClient';
import { useAuth } from './useAuth';

export interface ChangePasswordPageProps {
  mandatory?: boolean;
}

function formatChangePasswordError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code === 'CURRENT_PASSWORD_INVALID') {
      return 'Mật khẩu hiện tại không đúng.';
    }
    if (error.code === 'PASSWORD_WEAK') {
      return 'Mật khẩu mới quá phổ biến hoặc dễ đoán. Vui lòng chọn mật khẩu khác.';
    }
    if (error.code === 'VALIDATION_ERROR') {
      return 'Mật khẩu mới phải từ 8 đến 128 ký tự.';
    }
    if (error.code === 'AUTHENTICATION_REQUIRED') {
      return 'Phiên đăng nhập không còn hiệu lực. Vui lòng đăng nhập lại.';
    }
    if (error.code === 'CSRF_REJECTED' || error.code === 'ACCESS_DENIED') {
      return 'Yêu cầu bị từ chối bởi chính sách bảo mật.';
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
  return 'Đã xảy ra lỗi khi đổi mật khẩu.';
}

export function ChangePasswordPage({ mandatory = false }: ChangePasswordPageProps) {
  const { authorizedRequest, clearLocalSession, logoutUser } = useAuth();
  const navigate = useNavigate();

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) {
      return;
    }

    // Preserve raw password strings without trimming or normalizing.
    if (newPassword.length < 8 || newPassword.length > 128) {
      setErrorMessage('Mật khẩu mới phải có độ dài từ 8 đến 128 ký tự.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setErrorMessage('Xác nhận mật khẩu mới không khớp.');
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);

    try {
      await authorizedRequest((token) =>
        changeOwnPassword(
          token,
          {
            current_password: currentPassword,
            new_password: newPassword,
          },
          { userActivity: true },
        ),
      );
      clearLocalSession({
        broadcastRevoked: true,
        warning:
          'Đổi mật khẩu thành công. Tất cả phiên cũ đã bị thu hồi, vui lòng đăng nhập lại bằng mật khẩu mới.',
      });
      navigate('/login', { replace: true });
    } catch (error: unknown) {
      setErrorMessage(formatChangePasswordError(error));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section
      style={{
        maxWidth: '32rem',
        margin: mandatory ? '4rem auto' : '0',
        backgroundColor: '#ffffff',
        border: mandatory ? '1px solid #fcd34d' : '1px solid #cbd5e1',
        borderRadius: '0.75rem',
        padding: '1.5rem',
        fontFamily: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
      }}
    >
      <header style={{ marginBottom: '1.25rem' }}>
        <h1 style={{ margin: 0, fontSize: '1.375rem' }}>
          {mandatory ? 'Bắt buộc đổi mật khẩu' : 'Đổi mật khẩu'}
        </h1>
        <p style={{ margin: '0.35rem 0 0', color: '#475569', fontSize: '0.9rem' }}>
          {mandatory
            ? 'Tài khoản đang sử dụng mật khẩu tạm thời. Vui lòng đổi mật khẩu để tiếp tục sử dụng hệ thống.'
            : 'Sau khi đổi mật khẩu thành công, toàn bộ phiên đăng nhập sẽ bị thu hồi và bạn cần đăng nhập lại.'}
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

      <form onSubmit={handleSubmit} noValidate>
        <div style={{ marginBottom: '1rem' }}>
          <label
            htmlFor="current-password"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Mật khẩu hiện tại
          </label>
          <input
            id="current-password"
            type="password"
            autoComplete="current-password"
            required
            disabled={submitting}
            value={currentPassword}
            onChange={(event) => setCurrentPassword(event.target.value)}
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
            htmlFor="new-password"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Mật khẩu mới (8–128 ký tự)
          </label>
          <input
            id="new-password"
            type="password"
            autoComplete="new-password"
            required
            disabled={submitting}
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '0.55rem 0.75rem',
              borderRadius: '0.4rem',
              border: '1px solid #cbd5e1',
            }}
          />
        </div>

        <div style={{ marginBottom: '1.25rem' }}>
          <label
            htmlFor="confirm-password"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Xác nhận mật khẩu mới
          </label>
          <input
            id="confirm-password"
            type="password"
            autoComplete="new-password"
            required
            disabled={submitting}
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '0.55rem 0.75rem',
              borderRadius: '0.4rem',
              border: '1px solid #cbd5e1',
            }}
          />
        </div>

        <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
          <button
            type="submit"
            disabled={submitting}
            style={{
              padding: '0.65rem 1.25rem',
              borderRadius: '0.5rem',
              border: 'none',
              backgroundColor: submitting ? '#94a3b8' : '#0f172a',
              color: '#ffffff',
              fontWeight: 600,
              cursor: submitting ? 'not-allowed' : 'pointer',
            }}
          >
            {submitting ? 'Đang cập nhật...' : 'Cập nhật mật khẩu'}
          </button>

          {mandatory && (
            <button
              type="button"
              disabled={submitting}
              onClick={() => void logoutUser()}
              style={{
                padding: '0.65rem 1rem',
                borderRadius: '0.5rem',
                border: '1px solid #cbd5e1',
                backgroundColor: '#ffffff',
                color: '#0f172a',
                fontWeight: 600,
                cursor: submitting ? 'not-allowed' : 'pointer',
              }}
            >
              Đăng xuất
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
