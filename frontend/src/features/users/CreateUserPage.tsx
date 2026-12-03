import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router';
import { ApiClientError, createUser, type Role } from './apiClientProxy';
import { useAuth } from '../authentication/useAuth';

function formatCreateUserError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code === 'EMAIL_ALREADY_EXISTS') {
      return 'Email này đã tồn tại trong hệ thống.';
    }
    if (error.code === 'PASSWORD_WEAK') {
      return 'Mật khẩu tạm thời quá phổ biến hoặc dễ đoán. Vui lòng chọn mật khẩu khác.';
    }
    if (error.code === 'VALIDATION_ERROR') {
      return 'Thông tin tài khoản không hợp lệ (kiểm tra email, tên hiển thị và độ dài mật khẩu 8–128 ký tự).';
    }
    if (error.code === 'ACCESS_DENIED') {
      return 'Bạn không có quyền tạo tài khoản.';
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
  return 'Đã xảy ra lỗi khi tạo tài khoản.';
}

export function CreateUserPage() {
  const { authorizedRequest } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [role, setRole] = useState<Role>('DOCTOR');
  const [temporaryPassword, setTemporaryPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) {
      return;
    }

    const trimmedEmail = email.trim();
    const trimmedName = displayName.trim();
    if (!trimmedEmail || !trimmedName) {
      setErrorMessage('Vui lòng nhập đầy đủ email và tên hiển thị.');
      return;
    }
    if (temporaryPassword.length < 8 || temporaryPassword.length > 128) {
      setErrorMessage('Mật khẩu tạm thời phải từ 8 đến 128 ký tự.');
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);
    try {
      // Preserve raw temporaryPassword string without trimming or normalizing.
      const created = await authorizedRequest((token) =>
        createUser(
          token,
          {
            email: trimmedEmail,
            display_name: trimmedName,
            role,
            temporary_password: temporaryPassword,
          },
          { userActivity: true },
        ),
      );
      navigate(`/admin/users/${created.id}`, { replace: true });
    } catch (error: unknown) {
      setErrorMessage(formatCreateUserError(error));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section
      style={{
        maxWidth: '34rem',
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
        <h1 style={{ margin: '0.5rem 0 0', fontSize: '1.375rem' }}>Tạo tài khoản mới</h1>
        <p style={{ margin: '0.25rem 0 0', color: '#475569', fontSize: '0.875rem' }}>
          Tài khoản mới được tạo ở trạng thái ACTIVE và bắt buộc đổi mật khẩu ở lần đăng nhập đầu.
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
            htmlFor="create-user-email"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Email
          </label>
          <input
            id="create-user-email"
            type="email"
            required
            disabled={submitting}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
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
            htmlFor="create-user-name"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Tên hiển thị
          </label>
          <input
            id="create-user-name"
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
            htmlFor="create-user-role"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Vai trò
          </label>
          <select
            id="create-user-role"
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

        <div style={{ marginBottom: '1.25rem' }}>
          <label
            htmlFor="create-user-password"
            style={{ display: 'block', fontWeight: 600, marginBottom: '0.35rem' }}
          >
            Mật khẩu tạm thời (8–128 ký tự)
          </label>
          <input
            id="create-user-password"
            type="password"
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
          {submitting ? 'Đang tạo...' : 'Tạo tài khoản'}
        </button>
      </form>
    </section>
  );
}
