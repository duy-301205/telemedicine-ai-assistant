import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { ClinicalStatements } from './ClinicalStatements';

it('shows only populated columns and keeps free text outside the table', () => {
  render(
    <ClinicalStatements
      title="Thuốc"
      prefix="Thuốc:"
      statements={[
        { id: 'a', text: 'Thuốc: A (1 viên)' },
        { id: 'b', text: 'Thuốc: Không rõ tên' },
      ]}
      rows={[{ statementIds: ['a'], cells: { Thuốc: 'A', Liều: '1 viên' } }]}
    />,
  );
  expect(screen.getByRole('table', { name: 'Thuốc' })).toHaveTextContent('1 viên');
  expect(screen.getAllByRole('columnheader')).toHaveLength(2);
  expect(screen.getByText('Không rõ tên')).toBeInTheDocument();
  expect(screen.queryByText('A (1 viên)')).not.toBeInTheDocument();
});

it('does not restore edited or removed times from a multi-item AI row', () => {
  const rows = [
    {
      statementIds: ['a', 'b'],
      cells: { 'Xét nghiệm': 'Máu', 'Lấy mẫu': '07:00', 'Trả kết quả': '08:00' },
    },
  ];
  const original = { id: 'a', text: 'Máu lúc 07:00' };
  const { rerender } = render(
    <ClinicalStatements
      title="Máu"
      prefix=""
      rows={rows}
      statements={[original, { id: 'b', text: '09:00', edited: true }]}
    />,
  );
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(screen.getByText('09:00')).toBeInTheDocument();
  expect(screen.getByText('Bác sĩ chỉnh sửa')).toBeInTheDocument();
  rerender(<ClinicalStatements title="Máu" prefix="" rows={rows} statements={[original]} />);
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(screen.getByText(original.text)).toBeInTheDocument();
});
