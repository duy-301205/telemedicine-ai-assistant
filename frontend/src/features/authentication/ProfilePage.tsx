import { Link } from 'react-router';
import { Badge, Card, CardBody, CardFooter, CardHeader, IconKey } from '../../components/ui';
import { useAuth } from './useAuth';

export function ProfilePage() {
  const { user } = useAuth();

  if (!user) {
    return (
      <Card>
        <CardBody>
          <p role="status" style={{ margin: 0 }}>
            Không có thông tin tài khoản hiện tại.
          </p>
        </CardBody>
      </Card>
    );
  }

  return (
    <div style={{ maxWidth: '40rem' }}>
      <Card>
        <CardHeader title="Hồ sơ cá nhân" subtitle="Thông tin tài khoản nội bộ đang đăng nhập." />
        <CardBody>
          <dl className="tm-dl">
            <dt>Email</dt>
            <dd data-testid="profile-email">{user.email}</dd>

            <dt>Tên hiển thị</dt>
            <dd data-testid="profile-display-name">{user.display_name}</dd>

            <dt>Vai trò</dt>
            <dd>
              <Badge variant="primary" data-testid="profile-role">
                {user.role}
              </Badge>
            </dd>

            <dt>Trạng thái</dt>
            <dd>
              <Badge
                variant={user.status === 'ACTIVE' ? 'success' : 'danger'}
                data-testid="profile-status"
              >
                {user.status}
              </Badge>
            </dd>
          </dl>
        </CardBody>
        <CardFooter>
          <Link to="/me/password" className="tm-btn tm-btn--primary tm-btn--md">
            <IconKey />
            <span>Đổi mật khẩu</span>
          </Link>
        </CardFooter>
      </Card>
    </div>
  );
}
