import { Badge } from '../../components/ui';
import type { ClinicalRow } from './api';

interface Props {
  title: string;
  prefix: string;
  statements: { id: string; text: string; edited?: boolean }[];
  rows?: ClinicalRow[];
}

export function ClinicalStatements({ title, prefix, statements, rows = [] }: Props) {
  const eligible = new Set(statements.filter((s) => !s.edited).map((s) => s.id));
  const covered = new Set<string>();
  const visible = rows.filter((row) => {
    if (
      !row.statementIds.length ||
      !Object.keys(row.cells).length ||
      !row.statementIds.every((id) => eligible.has(id) && !covered.has(id))
    )
      return false;
    row.statementIds.forEach((id) => covered.add(id));
    return true;
  });
  const keys = new Set(visible.flatMap((row) => Object.keys(row.cells)));
  const columns = [
    'Thuốc',
    'Dạng',
    'Liều',
    'Cách dùng',
    'Trạng thái',
    'Thời gian',
    'Xét nghiệm',
    'Chỉ định',
    'Lấy mẫu',
    'Trả kết quả',
    'Chủ thể',
  ].filter((key) => keys.delete(key));
  columns.push(...keys);
  const prose = statements.filter((s) => !covered.has(s.id));
  return (
    <>
      {visible.length > 0 && (
        <div className="tm-clinical-scroll">
          <table aria-label={title}>
            <thead>
              <tr>
                {columns.map((key) => (
                  <th scope="col" key={key}>
                    {key}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map((row) => (
                <tr key={row.statementIds[0]}>
                  {columns.map((key) => {
                    const raw = row.cells[key];
                    const display =
                      key === 'Xét nghiệm' && raw
                        ? raw.replace(/^xét nghiệm\s+/i, '').trim() || raw
                        : raw || '—';
                    return <td key={key}>{display}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {prose.length > 0 && (
        <ul className="tm-report-list">
          {prose.map((stmt) => (
            <li key={stmt.id}>
              <span>
                {!stmt.edited && prefix && stmt.text.startsWith(prefix)
                  ? stmt.text.slice(prefix.length).trimStart()
                  : stmt.text}
              </span>{' '}
              {stmt.edited && <Badge variant="primary">Bác sĩ chỉnh sửa</Badge>}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
