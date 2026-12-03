import { useState, type FormEvent } from 'react';
import { Navigate, useLocation } from 'react-router';
import { ApiClientError } from './apiClient';
import { useAuth } from './useAuth';

interface LocationState {
  from?: { pathname?: string };
}

function formatLoginError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code === 'INVALID_CREDENTIALS') {
      return 'Email hoặc mật khẩu không đúng.';
    }
    if (error.code === 'LOGIN_RATE_LIMITED') {
      if (error.retryAfterSeconds !== undefined) {
        return `Quá nhiều lần đăng nhập thất bại. Vui lòng thử lại sau ${error.retryAfterSeconds} giây.`;
      }
      return 'Quá nhiều lần đăng nhập thất bại. Vui lòng thử lại sau.';
    }
    if (error.code === 'LOGIN_BODY_TOO_LARGE' || error.status === 413) {
      return 'Dữ liệu đăng nhập vượt quá kích thước cho phép.';
    }
    if (error.code === 'CSRF_REJECTED') {
      return 'Yêu cầu bị từ chối do kiểm tra bảo mật CSRF.';
    }
    if (error.code === 'VALIDATION_ERROR') {
      return 'Email hoặc định dạng dữ liệu không hợp lệ.';
    }
    if (
      error.category === 'unavailable' ||
      error.category === 'network' ||
      error.category === 'timeout'
    ) {
      return 'Dịch vụ xác thực tạm thời không khả dụng. Vui lòng thử lại sau.';
    }
    return error.message;
  }
  return 'Đã xảy ra lỗi không xác định khi đăng nhập.';
}

export function LoginPage() {
  const { status, sessionExpired, logoutWarning, loginUser } = useAuth();
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  if (status === 'restoring') {
    return (
      <main style={{ maxWidth: '28rem', margin: '4rem auto', padding: '1.5rem' }}>
        <p role="status">Đang kiểm tra phiên đăng nhập...</p>
      </main>
    );
  }

  if (status === 'password_change_required') {
    return <Navigate to="/account/change-required" replace />;
  }

  if (status === 'authenticated') {
    const state = location.state as LocationState | null;
    const target =
      state?.from?.pathname && state.from.pathname !== '/login' ? state.from.pathname : '/';
    return <Navigate to={target} replace />;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);

    try {
      // Preserve raw password string without trimming or normalizing.
      await loginUser(email, password);
    } catch (error: unknown) {
      setErrorMessage(formatLoginError(error));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main
      style={{
        maxWidth: '28rem',
        margin: '4rem auto',
        padding: '2rem',
        borderRadius: '0.75rem',
        border: '1px solid #cbd5e1',
        backgroundColor: '#ffffff',
        fontFamily: 'system-ui, -apple-system, Segoe UI, Roboto, sans-serif',
        color: '#0f172a',
      }}
    >
      <header style={{ marginBottom: '1.5rem' }}>
        <p
          style={{
            margin: 0,
            fontSize: '0.75rem',
            fontWeight: 600,
            textTransform: 'uppercase',
            letterSpacing: '0.05em',
            color: '#475569',
          }}
        >
          Telemedicine AI Prototype
        </p>
        <h1 style={{ margin: '0.25rem 0 0', fontSize: '1.5rem', fontWeight: 700 }}>Đăng nhập</h1>
      </header>

      {sessionExpired && (
        <div
          role="status"
          style={{
            marginBottom: '1rem',
            padding: '0.75rem',
            borderRadius: '0.5rem',
            border: '1px solid #fcd34d',
            backgroundColor: '#fffbeb',
            color: '#92400e',
            fontSize: '0.875rem',
          }}
        >
          Phiên làm việc đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại.
        </div>
      )}

      {logoutWarning && (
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
          {logoutWarning}
        </div>
      )}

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
            htmlFor="login-email"
            style={{
              display: 'block',
              marginBottom: '0.375rem',
              fontWeight: 600,
              fontSize: '0.875rem',
            }}
          >
            Email
          </label>
          <input
            id="login-email"
            name="email"
            type="email"
            autoComplete="email"
            required
            disabled={submitting}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '0.625rem 0.75rem',
              borderRadius: '0.5rem',
              border: '1px solid #cbd5e1',
              fontSize: '0.95rem',
            }}
          />
        </div>

        <div style={{ marginBottom: '1.25rem' }}>
          <label
            htmlFor="login-password"
            style={{
              display: 'block',
              marginBottom: '0.375rem',
              fontWeight: 600,
              fontSize: '0.875rem',
            }}
          >
            Mật khẩu
          </label>
          <input
            id="login-password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            disabled={submitting}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              padding: '0.625rem 0.75rem',
              borderRadius: '0.5rem',
              border: '1px solid #cbd5e1',
              fontSize: '0.95rem',
            }}
          />
        </div>

        <button
          type="submit"
          disabled={submitting}
          style={{
            width: '100%',
            padding: '0.7rem 1rem',
            borderRadius: '0.5rem',
            border: 'none',
            backgroundColor: submitting ? '#94a3b8' : '#0f172a',
            color: '#ffffff',
            fontSize: '0.95rem',
            fontWeight: 600,
            cursor: submitting ? 'not-allowed' : 'pointer',
          }}
        >
          {submitting ? 'Đang đăng nhập...' : 'Đăng nhập'}
        </button>
      </form>
    </main>
  );
}
