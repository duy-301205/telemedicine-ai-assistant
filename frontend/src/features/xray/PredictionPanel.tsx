import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  LoadingState,
} from '../../components/ui';
import {
  XRAY_LABEL_META,
  type XrayAnalysis,
  type XrayAnalysisErrorCode,
  type XrayLabel,
} from './api';

export interface PredictionPanelProps {
  analysis: XrayAnalysis | null;
  loading: boolean;
  processing: boolean;
  actionError: string | null;
  selectedLabel: XrayLabel | null;
  onSelectLabel: (label: XrayLabel | null) => void;
  onRun: () => void;
  onRetry: () => void;
  onRefresh: () => void;
}

function formatAnalysisErrorCode(code: XrayAnalysisErrorCode): string {
  switch (code) {
    case 'INVALID_FIXTURE':
      return 'Dữ liệu fixture Mock AI không hợp lệ. Không thể công bố điểm hoặc ROI.';
    case 'PROCESSING_UNAVAILABLE':
      return 'Dịch vụ phân tích Mock AI tạm thời gián đoạn. Vui lòng thử lại.';
    case 'PROCESSING_INTERRUPTED':
      return 'Lượt phân tích trước bị gián đoạn trước khi hoàn tất. Vui lòng thử lại.';
  }
}

export function PredictionPanel({
  analysis,
  loading,
  processing,
  actionError,
  selectedLabel,
  onSelectLabel,
  onRun,
  onRetry,
  onRefresh,
}: PredictionPanelProps) {
  return (
    <Card>
      <CardHeader
        title="Kết quả phân tích X-quang (3 nhãn)"
        subtitle="Kết quả Mock AI mô phỏng cho 3 nhãn MT2; không dùng để chẩn đoán xác định."
        actions={<Badge variant="info">Mock AI</Badge>}
      />
      <CardBody>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <Alert variant="info">
            Điểm số Mock AI độc lập từ 0 đến 1, không áp ngưỡng dương/âm và không thay thế đánh giá
            của bác sĩ. Vùng khoanh (ROI) là dữ liệu mô phỏng, không phải Grad-CAM thật.
          </Alert>

          {actionError && <Alert variant="danger">{actionError}</Alert>}

          {loading || processing ? (
            <LoadingState
              message={
                processing
                  ? 'Đang chạy phân tích Mock AI trên ảnh đã lưu...'
                  : 'Đang tải trạng thái phân tích X-quang...'
              }
            />
          ) : !analysis || analysis.status === 'not_started' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <p className="tm-text-muted" style={{ margin: 0, fontSize: 'var(--text-sm)' }}>
                Chưa chạy phân tích cho ảnh X-quang hiện hành. Nhấn nút bên dưới để bắt đầu lượt
                phân tích Mock AI.
              </p>
              <div>
                <Button type="button" variant="primary" onClick={onRun}>
                  Chạy phân tích Mock AI
                </Button>
              </div>
            </div>
          ) : analysis.status === 'in_progress' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <LoadingState message="Phân tích Mock AI đang được xử lý..." />
              <div>
                <Button type="button" variant="secondary" size="sm" onClick={onRefresh}>
                  Cập nhật trạng thái
                </Button>
              </div>
            </div>
          ) : analysis.status === 'no_fixture' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <Alert variant="warning">
                Ảnh chưa được Mock AI hỗ trợ. Không có điểm dự đoán hoặc vùng quan tâm (ROI) cho ảnh
                này.
              </Alert>
              <div className="tm-text-muted" style={{ fontSize: 'var(--text-xs)' }}>
                Provider: {analysis.provider.id} ({analysis.provider.version}) · Xử lý lúc{' '}
                {new Date(analysis.processedAt).toLocaleString('vi-VN')}
              </div>
            </div>
          ) : analysis.status === 'failed' ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <Alert variant="danger">
                <strong>Lỗi phân tích ({analysis.error.code}):</strong>{' '}
                {formatAnalysisErrorCode(analysis.error.code)}
              </Alert>
              {analysis.error.retryable && (
                <div>
                  <Button type="button" variant="primary" onClick={onRetry}>
                    Thử lại phân tích
                  </Button>
                </div>
              )}
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <div className="tm-text-muted" style={{ fontSize: 'var(--text-xs)' }}>
                Provider: {analysis.provider.id} ({analysis.provider.version}) · Xử lý lúc{' '}
                {new Date(analysis.processedAt).toLocaleString('vi-VN')}
              </div>

              <ul className="tm-xray-prediction-list">
                {XRAY_LABEL_META.map(({ label, viLabel }) => {
                  const prediction = analysis.predictions.find((item) => item.label === label);
                  if (!prediction) {
                    return null;
                  }
                  const hasRoi = prediction.rois.length > 0;
                  const isSelected = selectedLabel === label;
                  const pct = Math.round(prediction.score * 100);
                  return (
                    <li
                      key={label}
                      className={`tm-xray-prediction-item ${isSelected ? 'tm-xray-prediction-item--active' : ''}`}
                    >
                      <div className="tm-xray-prediction-item__head">
                        <div>
                          <div className="tm-xray-prediction-item__title">{label}</div>
                          <div className="tm-xray-prediction-item__sub">{viLabel}</div>
                        </div>
                        <span className="tm-mono tm-xray-score-value">
                          {prediction.score.toFixed(2)}
                        </span>
                      </div>

                      <div
                        className="tm-xray-score-track"
                        role="progressbar"
                        aria-label={`Điểm Mock ${label}`}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={pct}
                      >
                        <div className="tm-xray-score-fill" style={{ width: `${pct}%` }} />
                      </div>

                      <div className="tm-xray-prediction-item__foot">
                        <span className="tm-text-muted" style={{ fontSize: 'var(--text-xs)' }}>
                          {hasRoi ? `${prediction.rois.length} vùng ROI mô phỏng` : 'Không có ROI'}
                        </span>
                        {hasRoi && (
                          <Button
                            type="button"
                            size="sm"
                            variant={isSelected ? 'primary' : 'secondary'}
                            aria-pressed={isSelected}
                            onClick={() => onSelectLabel(isSelected ? null : label)}
                          >
                            {isSelected ? 'Đang chọn ROI' : 'Xem ROI'}
                          </Button>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>
      </CardBody>
    </Card>
  );
}
