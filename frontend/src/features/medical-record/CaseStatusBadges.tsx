import { Badge } from '../../components/ui';
import type { CaseSummary } from './apiClient';

export function CaseStatusBadges({ item }: { item: CaseSummary }) {
  const hasStatusFields =
    item.has_document !== undefined ||
    item.has_xray !== undefined ||
    item.has_confirmed_report !== undefined ||
    item.active_consultation_state !== undefined;

  if (!hasStatusFields) {
    return <span className="tm-muted">—</span>;
  }

  return (
    <div className="tm-report-badges">
      {item.active_consultation_state === 'IN_PROGRESS' && (
        <Badge variant="info">Đang hội chẩn</Badge>
      )}
      {item.active_consultation_state === 'PREPARING' && (
        <Badge variant="warning">Chuẩn bị hội chẩn</Badge>
      )}
      {item.has_confirmed_report && <Badge variant="success">Đã xác nhận báo cáo</Badge>}
      {item.has_document !== undefined && (
        <Badge variant={item.has_document ? 'neutral' : 'warning'}>
          {item.has_document ? 'Có PDF' : 'Thiếu PDF'}
        </Badge>
      )}
      {item.has_xray !== undefined && (
        <Badge variant={item.has_xray ? 'neutral' : 'warning'}>
          {item.has_xray ? 'Có X-quang' : 'Thiếu X-quang'}
        </Badge>
      )}
    </div>
  );
}
