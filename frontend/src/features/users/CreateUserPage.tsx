import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router';
import {
  Alert,
  Button,
  Card,
  CardBody,
  CardHeader,
  Input,
  PasswordInput,
  Select,
} from '../../components/ui';
import { useAuth } from '../authentication/useAuth';
import { ApiClientError, createUser, type Role } from './apiClientProxy';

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
    <div style={{ maxWidth: '38rem' }}>
      <div style={{ marginBottom: '1rem' }}>
        <Link to="/admin/users" style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
          ← Quay lại danh sách
        </Link>
      </div>

      <Card>
        <CardHeader
          title="Tạo tài khoản mới"
          subtitle="Tài khoản mới được tạo ở trạng thái ACTIVE và bắt buộc đổi mật khẩu ở lần đăng nhập đầu."
        />
        <CardBody>
          {errorMessage && (
            <Alert variant="danger" role="alert">
              {errorMessage}
            </Alert>
          )}

          <form onSubmit={handleSubmit} noValidate>
            <Input
              id="create-user-email"
              label="Email"
              type="email"
              placeholder="doctor@hospital.local"
              required
              disabled={submitting}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />

            <Input
              id="create-user-name"
              label="Tên hiển thị"
              type="text"
              maxLength={120}
              required
              disabled={submitting}
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
            />

            <Select
              id="create-user-role"
              label="Vai trò"
              disabled={submitting}
              value={role}
              onChange={(event) => setRole(event.target.value as Role)}
            >
              <option value="ADMIN">ADMIN</option>
              <option value="DOCTOR">DOCTOR</option>
              <option value="STAFF">STAFF</option>
            </Select>

            <PasswordInput
              id="create-user-password"
              label="Mật khẩu tạm thời (8–128 ký tự)"
              autoComplete="new-password"
              required
              disabled={submitting}
              value={temporaryPassword}
              onChange={(event) => setTemporaryPassword(event.target.value)}
            />

            <div style={{ display: 'flex', gap: '0.75rem', marginTop: '0.5rem' }}>
              <Button type="submit" variant="primary" disabled={submitting}>
                {submitting ? 'Đang tạo...' : 'Tạo tài khoản'}
              </Button>
              <Link to="/admin/users" className="tm-btn tm-btn--secondary tm-btn--md">
                Hủy
              </Link>
            </div>
          </form>
        </CardBody>
      </Card>
    </div>
  );
}
