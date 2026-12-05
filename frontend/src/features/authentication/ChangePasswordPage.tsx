import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import {
  Alert,
  Button,
  Card,
  CardBody,
  CardHeader,
  IconLogOut,
  PasswordInput,
} from '../../components/ui';
import { ApiClientError, changeOwnPassword } from './apiClient';
import { useAuth } from './useAuth';

export interface ChangePasswordPageProps {
  mandatory?: boolean;
  embedded?: boolean;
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

export function ChangePasswordPage({
  mandatory = false,
  embedded = false,
}: ChangePasswordPageProps) {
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

  const content = (
    <div style={embedded ? undefined : { width: '100%', maxWidth: '34rem' }}>
      <Card>
        <CardHeader
          title={mandatory ? 'Bắt buộc đổi mật khẩu' : 'Đổi mật khẩu'}
          subtitle={
            mandatory
              ? 'Tài khoản đang sử dụng mật khẩu tạm thời. Vui lòng đổi mật khẩu để tiếp tục.'
              : 'Sau khi đổi mật khẩu thành công, toàn bộ phiên đăng nhập hiện tại và cũ sẽ bị thu hồi.'
          }
        />
        <CardBody>
          {mandatory && (
            <Alert variant="warning" role="status">
              Phiên giới hạn chỉ cho phép đổi mật khẩu hoặc đăng xuất. Sau khi đổi thành công, bạn
              sẽ cần đăng nhập lại bằng mật khẩu mới.
            </Alert>
          )}

          {errorMessage && (
            <Alert variant="danger" role="alert">
              {errorMessage}
            </Alert>
          )}

          <form onSubmit={handleSubmit} noValidate>
            <PasswordInput
              id="current-password"
              label="Mật khẩu hiện tại"
              autoComplete="current-password"
              required
              disabled={submitting}
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
            />

            <PasswordInput
              id="new-password"
              label="Mật khẩu mới (8–128 ký tự)"
              autoComplete="new-password"
              helperText="Giữ nguyên mọi ký tự kể cả khoảng trắng đầu/cuối."
              required
              disabled={submitting}
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
            />

            <PasswordInput
              id="confirm-password"
              label="Xác nhận mật khẩu mới"
              autoComplete="new-password"
              required
              disabled={submitting}
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
            />

            <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', marginTop: '0.5rem' }}>
              <Button type="submit" variant="primary" disabled={submitting}>
                {submitting ? 'Đang cập nhật...' : 'Cập nhật mật khẩu'}
              </Button>

              {mandatory && (
                <Button
                  type="button"
                  variant="secondary"
                  disabled={submitting}
                  onClick={() => void logoutUser()}
                >
                  <IconLogOut />
                  <span>Đăng xuất</span>
                </Button>
              )}
            </div>
          </form>
        </CardBody>
      </Card>
    </div>
  );

  if (mandatory) {
    return <main className="tm-auth-layout">{content}</main>;
  }

  return content;
}
