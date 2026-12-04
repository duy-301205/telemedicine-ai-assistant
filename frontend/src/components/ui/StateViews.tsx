import { Alert } from './Alert';
import { Button } from './Button';

export function LoadingState({ message }: { message: string }) {
  return (
    <div className="tm-state-box" role="status">
      <div className="tm-spinner" aria-hidden="true" />
      <p style={{ margin: 0, fontWeight: 500 }}>{message}</p>
    </div>
  );
}

export function EmptyState({ message }: { message: string }) {
  return (
    <div className="tm-state-box">
      <p style={{ margin: 0 }}>{message}</p>
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <Alert variant="danger" role="alert">
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.75rem',
        }}
      >
        <span>{message}</span>
        {onRetry && (
          <Button variant="secondary" size="sm" onClick={onRetry}>
            Thử lại
          </Button>
        )}
      </div>
    </Alert>
  );
}
