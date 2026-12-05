import { useNavigate } from 'react-router';
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  IconKey,
  IconUser,
  PageHeader,
  Tabs,
  type TabItem,
} from '../../components/ui';
import { ChangePasswordPage } from './ChangePasswordPage';
import { useAuth } from './useAuth';
import { getInitials } from './userDisplay';

export type AccountSettingsTab = 'profile' | 'security';

export interface AccountSettingsPageProps {
  activeTab: AccountSettingsTab;
}

const ACCOUNT_TABS: readonly TabItem<AccountSettingsTab>[] = [
  { id: 'profile', label: 'Thông tin cá nhân', icon: <IconUser /> },
  { id: 'security', label: 'Bảo mật', icon: <IconKey /> },
];

export function AccountSettingsPage({ activeTab }: AccountSettingsPageProps) {
  const { user } = useAuth();
  const navigate = useNavigate();

  const handleTabChange = (nextTab: AccountSettingsTab) => {
    navigate(nextTab === 'security' ? '/me/password' : '/me');
  };

  if (!user) {
    return (
      <div className="tm-container-narrow">
        <Card>
          <CardBody>
            <p role="status" style={{ margin: 0 }}>
              Không có thông tin tài khoản hiện tại.
            </p>
          </CardBody>
        </Card>
      </div>
    );
  }

  return (
    <div
      className="tm-container-narrow"
      style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}
    >
      <PageHeader
        title="Cài đặt tài khoản"
        subtitle="Xem thông tin tài khoản nội bộ và quản lý mật khẩu đăng nhập."
      />

      <Tabs
        tabs={ACCOUNT_TABS}
        activeTab={activeTab}
        onChange={handleTabChange}
        ariaLabel="Cài đặt tài khoản"
      />

      {activeTab === 'profile' ? (
        <div role="tabpanel" id="tabpanel-profile" aria-labelledby="tab-profile">
          <Card>
            <CardHeader
              title="Thông tin cá nhân"
              subtitle="Thông tin tài khoản nội bộ đang đăng nhập. Liên hệ quản trị viên nếu cần điều chỉnh vai trò."
            />
            <CardBody>
              <div className="tm-profile-summary">
                <span className="tm-avatar tm-avatar--lg" aria-hidden="true">
                  {getInitials(user.display_name, user.email)}
                </span>
                <div>
                  <div className="tm-profile-summary__name">{user.display_name}</div>
                  <div className="tm-profile-summary__email">{user.email}</div>
                </div>
              </div>

              <dl className="tm-dl">
                <dt>Tên hiển thị</dt>
                <dd data-testid="profile-display-name">{user.display_name}</dd>

                <dt>Email</dt>
                <dd data-testid="profile-email">{user.email}</dd>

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
          </Card>
        </div>
      ) : (
        <div role="tabpanel" id="tabpanel-security" aria-labelledby="tab-security">
          <ChangePasswordPage embedded />
        </div>
      )}
    </div>
  );
}
