import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  DataTable,
  EmptyState,
  ErrorState,
  LoadingState,
  Select,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  createCase,
  formatMedicalRecordError,
  listCaseAssignees,
  listCases,
  type AccountOption,
  type CaseSummary,
} from './apiClient';

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString('vi-VN');
}

export function CaseListPage() {
  const { status: authStatus, user, authorizedRequest } = useAuth();
  const navigate = useNavigate();

  const [items, setItems] = useState<CaseSummary[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [assignees, setAssignees] = useState<AccountOption[]>([]);
  const [assigneesCursor, setAssigneesCursor] = useState<string | null>(null);
  const [assigneesLoading, setAssigneesLoading] = useState(false);
  const [assigneesError, setAssigneesError] = useState<string | null>(null);
  const [selectedDoctorId, setSelectedDoctorId] = useState('');

  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  const isStaff = user?.role === 'STAFF';
  const isDoctor = user?.role === 'DOCTOR';

  const loadInitialCases = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const page = await authorizedRequest((token) => listCases(token, { limit: 25 }));
      setItems(page.items);
      setNextCursor(page.next_cursor);
    } catch (error: unknown) {
      setLoadError(formatMedicalRecordError(error));
    } finally {
      setLoading(false);
    }
  }, [authorizedRequest]);

  const loadAssignees = useCallback(
    async (cursor?: string | null) => {
      if (!isStaff) {
        return;
      }
      setAssigneesLoading(true);
      setAssigneesError(null);
      try {
        const page = await authorizedRequest((token) =>
          listCaseAssignees(token, { limit: 25, cursor }),
        );
        setAssignees((prev) => {
          const merged = cursor ? [...prev, ...page.items] : page.items;
          if (merged.length > 0 && !merged.some((item) => item.id === selectedDoctorId)) {
            setSelectedDoctorId(merged[0].id);
          } else if (merged.length === 0) {
            setSelectedDoctorId('');
          }
          return merged;
        });
        setAssigneesCursor(page.next_cursor);
      } catch (error: unknown) {
        setAssigneesError(formatMedicalRecordError(error));
      } finally {
        setAssigneesLoading(false);
      }
    },
    [authorizedRequest, isStaff, selectedDoctorId],
  );

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) {
        return loadInitialCases();
      }
      return undefined;
    });
    return () => {
      cancelled = true;
    };
  }, [authStatus, loadInitialCases]);

  useEffect(() => {
    if (authStatus !== 'authenticated' || !isStaff) {
      return undefined;
    }
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) {
        return loadAssignees(null);
      }
      return undefined;
    });
    return () => {
      cancelled = true;
    };
  }, [authStatus, isStaff, loadAssignees]);

  const handleLoadMoreCases = async () => {
    if (!nextCursor || loadingMore) {
      return;
    }
    setLoadingMore(true);
    try {
      const page = await authorizedRequest((token) =>
        listCases(token, { limit: 25, cursor: nextCursor }),
      );
      setItems((prev) => [...prev, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch (error: unknown) {
      setLoadError(formatMedicalRecordError(error));
    } finally {
      setLoadingMore(false);
    }
  };

  const handleCreateCase = async (event?: FormEvent) => {
    event?.preventDefault();
    if (creating) {
      return;
    }
    if (isStaff && !selectedDoctorId) {
      setCreateError('Vui lòng chọn bác sĩ phụ trách.');
      return;
    }
    setCreating(true);
    setCreateError(null);
    try {
      const created = await authorizedRequest((token) =>
        createCase(token, isDoctor ? null : selectedDoctorId),
      );
      navigate(`/medical-record/cases/${created.id}`);
    } catch (error: unknown) {
      setCreateError(formatMedicalRecordError(error));
      if (isStaff && error instanceof ApiClientError && error.code === 'CASE_TARGET_INELIGIBLE') {
        void loadAssignees(null);
      }
    } finally {
      setCreating(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <Card>
        <CardHeader
          title="Tiếp nhận ca bệnh"
          subtitle="Tạo ca bệnh mới để tải hồ sơ PDF tổng hợp và chuẩn bị hội chẩn."
          actions={<Badge variant="primary">Feature 003 · Mock AI</Badge>}
        />
        <CardBody>
          {createError && (
            <div style={{ marginBottom: '1rem' }}>
              <Alert variant="danger">{createError}</Alert>
            </div>
          )}

          {isDoctor && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
              <Button type="button" disabled={creating} onClick={() => void handleCreateCase()}>
                {creating ? 'Đang tạo ca...' : 'Tạo ca bệnh mới'}
              </Button>
              <span className="tm-text-muted" style={{ fontSize: 'var(--text-sm)' }}>
                Bạn sẽ tự động trở thành bác sĩ phụ trách ca vừa tạo.
              </span>
            </div>
          )}

          {isStaff && (
            <form
              onSubmit={(e) => void handleCreateCase(e)}
              style={{ display: 'flex', flexDirection: 'column', gap: '1rem', maxWidth: '32rem' }}
            >
              {assigneesError && <Alert variant="danger">{assigneesError}</Alert>}
              <Select
                id="responsible-doctor-select"
                label="Bác sĩ phụ trách"
                value={selectedDoctorId}
                onChange={(e) => setSelectedDoctorId(e.target.value)}
                disabled={assigneesLoading || assignees.length === 0}
              >
                {assignees.length > 0 ? (
                  assignees.map((doc) => (
                    <option key={doc.id} value={doc.id}>
                      {doc.display_name} ({doc.role})
                    </option>
                  ))
                ) : (
                  <option value="">
                    {assigneesLoading ? 'Đang tải danh sách bác sĩ...' : 'Chưa có bác sĩ khả dụng'}
                  </option>
                )}
              </Select>
              <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
                <Button type="submit" disabled={creating || !selectedDoctorId || assigneesLoading}>
                  {creating ? 'Đang tạo ca...' : 'Tạo ca bệnh mới'}
                </Button>
                {assigneesCursor && (
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={assigneesLoading}
                    onClick={() => void loadAssignees(assigneesCursor)}
                  >
                    {assigneesLoading ? 'Đang tải...' : 'Tải thêm bác sĩ'}
                  </Button>
                )}
              </div>
            </form>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Danh sách ca bệnh được cấp quyền"
          subtitle="Chỉ hiển thị các ca mà bạn phụ trách hoặc được cấp quyền thành viên."
        />
        <CardBody>
          {loading ? (
            <LoadingState message="Đang tải danh sách ca bệnh..." />
          ) : loadError ? (
            <ErrorState message={loadError} onRetry={() => void loadInitialCases()} />
          ) : items.length === 0 ? (
            <EmptyState message="Chưa có ca bệnh nào. Hãy tạo ca bệnh mới hoặc yêu cầu bác sĩ phụ trách cấp quyền thành viên." />
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
              <DataTable headers={['Mã ca bệnh', 'Thời điểm tạo', 'Thao tác']}>
                {items.map((row) => (
                  <tr key={row.id}>
                    <td>
                      <Link to={`/medical-record/cases/${row.id}`} className="tm-mono">
                        {row.id}
                      </Link>
                    </td>
                    <td>{formatTimestamp(row.created_at)}</td>
                    <td>
                      <Link to={`/medical-record/cases/${row.id}`}>
                        <Button variant="secondary" size="sm">
                          Mở chi tiết
                        </Button>
                      </Link>
                    </td>
                  </tr>
                ))}
              </DataTable>
              {nextCursor && (
                <div>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={loadingMore}
                    onClick={() => void handleLoadMoreCases()}
                  >
                    {loadingMore ? 'Đang tải...' : 'Tải thêm ca bệnh'}
                  </Button>
                </div>
              )}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
