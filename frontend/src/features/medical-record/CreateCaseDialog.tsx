import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { Alert, Button, Modal, Select } from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  createCase,
  formatMedicalRecordError,
  listCaseAssignees,
  type AccountOption,
  type CaseSummary,
} from './apiClient';

export interface CreateCaseDialogProps {
  open: boolean;
  onClose: () => void;
  onCreated?: (created: CaseSummary) => void;
}

export function CreateCaseDialog({ open, onClose, onCreated }: CreateCaseDialogProps) {
  const { user, authorizedRequest } = useAuth();
  const navigate = useNavigate();

  const isStaff = user?.role === 'STAFF';
  const isDoctor = user?.role === 'DOCTOR';

  const [assignees, setAssignees] = useState<AccountOption[]>([]);
  const [assigneesCursor, setAssigneesCursor] = useState<string | null>(null);
  const [assigneesLoading, setAssigneesLoading] = useState(false);
  const [assigneesError, setAssigneesError] = useState<string | null>(null);
  const [selectedDoctorId, setSelectedDoctorId] = useState('');

  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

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
          setSelectedDoctorId((currentSelected) => {
            if (merged.length > 0 && !merged.some((item) => item.id === currentSelected)) {
              return merged[0].id;
            }
            return merged.length === 0 ? '' : currentSelected;
          });
          return merged;
        });
        setAssigneesCursor(page.next_cursor);
      } catch (error: unknown) {
        setAssigneesError(formatMedicalRecordError(error));
      } finally {
        setAssigneesLoading(false);
      }
    },
    [authorizedRequest, isStaff],
  );

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (cancelled) {
        return undefined;
      }
      setCreateError(null);
      if (isStaff) {
        return loadAssignees(null);
      }
      return undefined;
    });
    return () => {
      cancelled = true;
    };
  }, [open, isStaff, loadAssignees]);

  if (!open || (!isDoctor && !isStaff)) {
    return null;
  }

  const handleSubmit = async (event?: FormEvent) => {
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
      onClose();
      if (onCreated) {
        onCreated(created);
      } else {
        navigate(`/medical-record/cases/${created.id}`);
      }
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
    <Modal
      title="Tạo ca bệnh mới"
      onClose={onClose}
      disabled={creating}
      footer={
        <>
          <Button type="button" variant="secondary" disabled={creating} onClick={onClose}>
            Hủy
          </Button>
          <Button
            type="submit"
            form="create-case-dialog-form"
            disabled={creating || (isStaff && (!selectedDoctorId || assigneesLoading))}
          >
            {creating ? 'Đang tạo ca...' : 'Tạo ca bệnh'}
          </Button>
        </>
      }
    >
      <form
        id="create-case-dialog-form"
        onSubmit={(e) => void handleSubmit(e)}
        style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}
      >
        {createError && <Alert variant="danger">{createError}</Alert>}

        {isDoctor && (
          <Alert variant="info">
            Bạn sẽ tự động trở thành <strong>bác sĩ phụ trách</strong> của ca bệnh mới và có toàn
            quyền quản lý thành viên trên ca này.
          </Alert>
        )}

        {isStaff && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
            {assigneesError && <Alert variant="danger">{assigneesError}</Alert>}
            <Select
              id="responsible-doctor-select"
              label="Bác sĩ phụ trách"
              value={selectedDoctorId}
              onChange={(e) => setSelectedDoctorId(e.target.value)}
              disabled={assigneesLoading || assignees.length === 0 || creating}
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
            {assigneesCursor && (
              <div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={assigneesLoading || creating}
                  onClick={() => void loadAssignees(assigneesCursor)}
                >
                  {assigneesLoading ? 'Đang tải...' : 'Tải thêm bác sĩ'}
                </Button>
              </div>
            )}
          </div>
        )}
      </form>
    </Modal>
  );
}
