import { useCallback, useEffect, useState, type FormEvent } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  LoadingState,
  Select,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  formatMedicalRecordError,
  grantCaseAccess,
  listCaseMemberCandidates,
  listCaseMembers,
  revokeCaseAccess,
  type AccountOption,
  type CaseMember,
} from './apiClient';

interface CaseMembersProps {
  caseId: string;
  onCaseLostAccess?: () => void;
}

export function CaseMembers({ caseId, onCaseLostAccess }: CaseMembersProps) {
  const { authorizedRequest } = useAuth();
  const [members, setMembers] = useState<CaseMember[]>([]);
  const [candidates, setCandidates] = useState<AccountOption[]>([]);
  const [candidateCursor, setCandidateCursor] = useState<string | null>(null);
  const [selectedCandidateId, setSelectedCandidateId] = useState('');

  const [loading, setLoading] = useState(true);
  const [loadingCandidates, setLoadingCandidates] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [revokingId, setRevokingId] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [membersRes, candidatesRes] = await Promise.all([
        authorizedRequest((token) => listCaseMembers(token, caseId)),
        authorizedRequest((token) => listCaseMemberCandidates(token, caseId, { limit: 25 })),
      ]);
      setMembers(membersRes.items);
      setCandidates(candidatesRes.items);
      setCandidateCursor(candidatesRes.next_cursor);
      setSelectedCandidateId(candidatesRes.items[0]?.id ?? '');
    } catch (err: unknown) {
      if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
        onCaseLostAccess?.();
        return;
      }
      setError(formatMedicalRecordError(err));
    } finally {
      setLoading(false);
    }
  }, [authorizedRequest, caseId, onCaseLostAccess]);

  useEffect(() => {
    let cancelled = false;
    void Promise.resolve().then(() => {
      if (!cancelled) {
        return loadAll();
      }
      return undefined;
    });
    return () => {
      cancelled = true;
    };
  }, [loadAll]);

  const handleLoadMoreCandidates = async () => {
    if (!candidateCursor || loadingCandidates) {
      return;
    }
    setLoadingCandidates(true);
    try {
      const page = await authorizedRequest((token) =>
        listCaseMemberCandidates(token, caseId, { limit: 25, cursor: candidateCursor }),
      );
      setCandidates((prev) => [...prev, ...page.items]);
      setCandidateCursor(page.next_cursor);
    } catch (err: unknown) {
      setActionError(formatMedicalRecordError(err));
    } finally {
      setLoadingCandidates(false);
    }
  };

  const handleGrant = async (event: FormEvent) => {
    event.preventDefault();
    if (!selectedCandidateId || submitting) {
      return;
    }
    setSubmitting(true);
    setActionError(null);
    try {
      await authorizedRequest((token) => grantCaseAccess(token, caseId, selectedCandidateId));
      await loadAll();
    } catch (err: unknown) {
      if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
        onCaseLostAccess?.();
        return;
      }
      setActionError(formatMedicalRecordError(err));
      if (err instanceof ApiClientError && err.code === 'CASE_TARGET_INELIGIBLE') {
        await loadAll();
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleRevoke = async (userId: string) => {
    if (revokingId) {
      return;
    }
    setRevokingId(userId);
    setActionError(null);
    try {
      await authorizedRequest((token) => revokeCaseAccess(token, caseId, userId));
      await loadAll();
    } catch (err: unknown) {
      if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
        onCaseLostAccess?.();
        return;
      }
      setActionError(formatMedicalRecordError(err));
    } finally {
      setRevokingId(null);
    }
  };

  return (
    <Card>
      <CardHeader
        title="Thành viên được cấp quyền"
        subtitle="Chỉ bác sĩ phụ trách ca có thể cấp hoặc thu hồi quyền truy cập cho DOCTOR/STAFF đang hoạt động."
      />
      <CardBody>
        {loading ? (
          <LoadingState message="Đang tải danh sách thành viên..." />
        ) : error ? (
          <ErrorState message={error} onRetry={() => void loadAll()} />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
            {actionError && <Alert variant="danger">{actionError}</Alert>}

            <form
              onSubmit={(e) => void handleGrant(e)}
              style={{ display: 'flex', gap: '0.75rem', alignItems: 'flex-end', flexWrap: 'wrap' }}
            >
              <div style={{ minWidth: '16rem', flex: '1 1 16rem' }}>
                <Select
                  id="case-member-candidate-select"
                  label="Cấp quyền thành viên"
                  value={selectedCandidateId}
                  onChange={(e) => setSelectedCandidateId(e.target.value)}
                  disabled={submitting || candidates.length === 0}
                >
                  {candidates.length > 0 ? (
                    candidates.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.display_name} ({c.role})
                      </option>
                    ))
                  ) : (
                    <option value="">Không còn tài khoản đủ điều kiện</option>
                  )}
                </Select>
              </div>
              <Button type="submit" disabled={submitting || !selectedCandidateId}>
                {submitting ? 'Đang cấp...' : 'Cấp quyền'}
              </Button>
              {candidateCursor && (
                <Button
                  type="button"
                  variant="secondary"
                  disabled={loadingCandidates}
                  onClick={() => void handleLoadMoreCandidates()}
                >
                  {loadingCandidates ? 'Đang tải...' : 'Tải thêm ứng viên'}
                </Button>
              )}
            </form>

            {members.length === 0 ? (
              <EmptyState message="Chưa có thành viên bổ sung. Hiện chỉ có bác sĩ phụ trách truy cập ca bệnh này." />
            ) : (
              <ul
                style={{
                  listStyle: 'none',
                  margin: 0,
                  padding: 0,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.5rem',
                }}
              >
                {members.map((member) => (
                  <li
                    key={member.user_id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: '0.75rem',
                      padding: '0.6rem 0.75rem',
                      border: '1px solid var(--color-border)',
                      borderRadius: 'var(--radius-sm)',
                    }}
                  >
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.5rem',
                        flexWrap: 'wrap',
                      }}
                    >
                      <span className="tm-mono" style={{ fontSize: 'var(--text-sm)' }}>
                        {member.user_id}
                      </span>
                      <Badge variant="neutral">
                        Cấp lúc {new Date(member.granted_at).toLocaleString('vi-VN')}
                      </Badge>
                    </div>
                    <Button
                      type="button"
                      variant="danger"
                      size="sm"
                      disabled={revokingId === member.user_id}
                      onClick={() => void handleRevoke(member.user_id)}
                    >
                      {revokingId === member.user_id ? 'Đang thu hồi...' : 'Thu hồi'}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
