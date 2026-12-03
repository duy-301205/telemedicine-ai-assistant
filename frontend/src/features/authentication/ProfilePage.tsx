import { Link } from 'react-router';
import { useAuth } from './useAuth';

export function ProfilePage() {
  const { user } = useAuth();

  if (!user) {
    return (
      <section style={{ padding: '1.5rem', backgroundColor: '#ffffff', borderRadius: '0.75rem' }}>
        <p role="status">Không có thông tin tài khoản hiện tại.</p>
      </section>
    );
  }

  return (
    <section
      style={{
        maxWidth: '36rem',
        backgroundColor: '#ffffff',
        border: '1px solid #cbd5e1',
        borderRadius: '0.75rem',
        padding: '1.5rem',
      }}
    >
      <header style={{ marginBottom: '1.25rem' }}>
        <h1 style={{ margin: 0, fontSize: '1.375rem' }}>Hồ sơ cá nhân</h1>
        <p style={{ margin: '0.25rem 0 0', color: '#475569', fontSize: '0.9rem' }}>
          Thông tin tài khoản nội bộ đang đăng nhập.
        </p>
      </header>

      <dl
        style={{
          display: 'grid',
          gridTemplateColumns: '10rem 1fr',
          gap: '0.75rem 1rem',
          margin: '0 0 1.5rem',
          fontSize: '0.95rem',
        }}
      >
        <dt style={{ fontWeight: 600, color: '#475569' }}>Email</dt>
        <dd style={{ margin: 0 }} data-testid="profile-email">
          {user.email}
        </dd>

        <dt style={{ fontWeight: 600, color: '#475569' }}>Tên hiển thị</dt>
        <dd style={{ margin: 0 }} data-testid="profile-display-name">
          {user.display_name}
        </dd>

        <dt style={{ fontWeight: 600, color: '#475569' }}>Vai trò</dt>
        <dd style={{ margin: 0, fontWeight: 600 }} data-testid="profile-role">
          {user.role}
        </dd>

        <dt style={{ fontWeight: 600, color: '#475569' }}>Trạng thái</dt>
        <dd style={{ margin: 0 }} data-testid="profile-status">
          {user.status}
        </dd>
      </dl>

      <Link
        to="/me/password"
        style={{
          display: 'inline-block',
          padding: '0.55rem 1rem',
          borderRadius: '0.5rem',
          backgroundColor: '#0f172a',
          color: '#ffffff',
          textDecoration: 'none',
          fontWeight: 600,
          fontSize: '0.9rem',
        }}
      >
        Đổi mật khẩu
      </Link>
    </section>
  );
}
