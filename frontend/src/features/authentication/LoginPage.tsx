import { useState, type FormEvent } from 'react';
import { Navigate, useLocation } from 'react-router';
import {
  Alert,
  Button,
  Card,
  CardBody,
  IconActivity,
  Input,
  LoadingState,
  PasswordInput,
} from '../../components/ui';
import { ApiClientError } from './apiClient';
import { useAuth } from './useAuth';

interface LocationState {
  from?: { pathname?: string; search?: string };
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
      <div className="tm-auth-card">
        <Card>
          <CardBody>
            <LoadingState message="Đang kiểm tra phiên đăng nhập..." />
          </CardBody>
        </Card>
      </div>
    );
  }

  if (status === 'password_change_required') {
    return <Navigate to="/account/change-required" replace />;
  }

  if (status === 'authenticated') {
    const state = location.state as LocationState | null;
    const target =
      state?.from?.pathname && state.from.pathname !== '/login'
        ? `${state.from.pathname}${state.from.search ?? ''}`
        : '/';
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
    <main className="tm-auth-card">
      <Card>
        <CardBody>
          <header className="tm-auth-header">
            <span className="tm-sidebar__logo">
              <IconActivity />
            </span>
            <div>
              <p
                style={{
                  margin: 0,
                  fontSize: 'var(--text-xs)',
                  fontWeight: 700,
                  textTransform: 'uppercase',
                  letterSpacing: '0.05em',
                  color: 'var(--color-primary)',
                }}
              >
                Telemedicine AI Prototype
              </p>
              <h1 style={{ fontSize: 'var(--text-2xl)', fontWeight: 700 }}>Đăng nhập</h1>
            </div>
          </header>

          {sessionExpired && (
            <Alert variant="warning" role="status">
              Phiên làm việc đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại.
            </Alert>
          )}

          {logoutWarning && (
            <Alert variant="danger" role="alert">
              {logoutWarning}
            </Alert>
          )}

          {errorMessage && (
            <Alert variant="danger" role="alert">
              {errorMessage}
            </Alert>
          )}

          <form onSubmit={handleSubmit} noValidate>
            <Input
              id="login-email"
              name="email"
              label="Email"
              type="email"
              autoComplete="email"
              placeholder="doctor@hospital.local"
              required
              disabled={submitting}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />

            <PasswordInput
              id="login-password"
              name="password"
              label="Mật khẩu"
              autoComplete="current-password"
              required
              disabled={submitting}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />

            <Button type="submit" variant="primary" size="lg" fullWidth disabled={submitting}>
              {submitting ? 'Đang đăng nhập...' : 'Đăng nhập'}
            </Button>
          </form>
        </CardBody>
      </Card>
    </main>
  );
}
