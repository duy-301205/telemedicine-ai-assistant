import { Button } from './Button';

export interface PaginationProps {
  page: number;
  pageSize: number;
  total: number;
  itemLabel?: string;
  loading?: boolean;
  onPageChange: (nextPage: number) => void;
}

export function Pagination({
  page,
  pageSize,
  total,
  itemLabel = 'mục',
  loading = false,
  onPageChange,
}: PaginationProps) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <footer className="tm-pagination">
      <span>
        Trang {page} / {totalPages} (Tổng {total} {itemLabel})
      </span>
      <div className="tm-pagination__actions">
        <Button
          variant="secondary"
          size="sm"
          disabled={loading || page <= 1}
          onClick={() => onPageChange(Math.max(1, page - 1))}
        >
          Trang trước
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={loading || page >= totalPages}
          onClick={() => onPageChange(page + 1)}
        >
          Trang sau
        </Button>
      </div>
    </footer>
  );
}
