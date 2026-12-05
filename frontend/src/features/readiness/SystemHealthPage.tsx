import { PageHeader } from '../../components/ui';
import { ReadinessPanel } from './ReadinessPanel';

export function SystemHealthPage() {
  return (
    <div
      className="tm-container-narrow"
      style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}
    >
      <PageHeader
        title="Trạng thái hệ thống"
        subtitle="Theo dõi kết nối thời gian thực tới Backend API và cơ sở dữ liệu PostgreSQL."
      />
      <ReadinessPanel />
    </div>
  );
}
