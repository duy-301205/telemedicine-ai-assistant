import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Modal } from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  MAX_XRAY_SOURCE_BYTES,
  type XrayImageResponse,
  formatXrayError,
  replaceCurrentXrayImage,
  uploadXrayImage,
} from './api';

const ALLOWED_MIME_TYPES = new Set(['image/png', 'image/jpeg']);
const ALLOWED_EXTENSIONS = ['.png', '.jpg', '.jpeg'];

function isAllowedXrayFile(file: File): boolean {
  if (file.type && ALLOWED_MIME_TYPES.has(file.type.toLowerCase())) {
    return true;
  }
  const lowerName = file.name.toLowerCase();
  return ALLOWED_EXTENSIONS.some((ext) => lowerName.endsWith(ext));
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export interface XrayUploadDialogProps {
  open: boolean;
  mode: 'upload' | 'replace';
  caseId: string;
  currentImageId?: string | null;
  onClose: () => void;
  onSuccess: (caseId: string, response: XrayImageResponse) => void;
  onCaseLostAccess?: () => void;
}

export function XrayUploadDialog({
  open,
  mode,
  caseId,
  currentImageId,
  onClose,
  onSuccess,
  onCaseLostAccess,
}: XrayUploadDialogProps) {
  const { authorizedRequest } = useAuth();
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [confirmedPa, setConfirmedPa] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const activeCaseIdRef = useRef(caseId);
  const expectedImageIdRef = useRef(currentImageId ?? null);
  const submitInFlightRef = useRef(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    activeCaseIdRef.current = caseId;
  }, [caseId]);

  useEffect(() => {
    expectedImageIdRef.current = currentImageId ?? null;
  }, [currentImageId]);

  if (!open) {
    return null;
  }

  const handleFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    setErrorMessage(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    if (!isAllowedXrayFile(file)) {
      setSelectedFile(null);
      setErrorMessage('Chỉ chấp nhận ảnh PNG hoặc JPEG (.png, .jpg, .jpeg).');
      return;
    }
    if (file.size <= 0) {
      setSelectedFile(null);
      setErrorMessage('Tệp ảnh rỗng, vui lòng chọn tệp hợp lệ.');
      return;
    }
    if (file.size > MAX_XRAY_SOURCE_BYTES) {
      setSelectedFile(null);
      setErrorMessage('Kích thước tệp vượt quá giới hạn 10 MiB.');
      return;
    }
    setSelectedFile(file);
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (submitInFlightRef.current) {
      return;
    }
    if (!selectedFile) {
      setErrorMessage('Vui lòng chọn tệp ảnh X-quang PNG hoặc JPEG.');
      return;
    }
    if (!confirmedPa) {
      setErrorMessage('Vui lòng xác nhận ảnh X-quang ngực thẳng (PA) trước khi tải lên.');
      return;
    }
    if (mode === 'replace' && !currentImageId) {
      setErrorMessage('Không xác định được ảnh hiện tại để thay thế.');
      return;
    }

    const submitCaseId = caseId;
    const submitImageId = currentImageId ?? null;
    submitInFlightRef.current = true;
    setSubmitting(true);
    setErrorMessage(null);

    try {
      const response = await authorizedRequest((accessToken) =>
        mode === 'replace' && submitImageId
          ? replaceCurrentXrayImage(accessToken, submitCaseId, submitImageId, selectedFile, true)
          : uploadXrayImage(accessToken, submitCaseId, selectedFile, true),
      );

      if (!mountedRef.current || activeCaseIdRef.current !== submitCaseId) {
        return;
      }
      if (mode === 'replace' && expectedImageIdRef.current !== submitImageId) {
        return;
      }
      onSuccess(submitCaseId, response);
    } catch (error) {
      if (!mountedRef.current || activeCaseIdRef.current !== submitCaseId) {
        return;
      }
      if (error instanceof ApiClientError && (error.status === 403 || error.status === 404)) {
        if (error.code !== 'XRAY_IMAGE_NOT_FOUND' && error.code !== 'IMAGE_NOT_FOUND') {
          onCaseLostAccess?.();
        }
      }
      setErrorMessage(formatXrayError(error));
    } finally {
      submitInFlightRef.current = false;
      if (mountedRef.current && activeCaseIdRef.current === submitCaseId) {
        setSubmitting(false);
      }
    }
  };

  const title = mode === 'replace' ? 'Thay thế ảnh X-quang ngực' : 'Tải lên ảnh X-quang ngực';
  const submitLabel = submitting
    ? 'Đang tải lên...'
    : mode === 'replace'
      ? 'Xác nhận thay thế'
      : 'Tải lên ảnh X-quang';

  return (
    <Modal
      title={title}
      ariaLabel={title}
      onClose={() => {
        if (!submitting) {
          onClose();
        }
      }}
      disabled={submitting}
      footer={
        <>
          <Button type="button" variant="secondary" onClick={onClose} disabled={submitting}>
            Hủy
          </Button>
          <Button
            type="submit"
            form="xray-upload-form"
            variant="primary"
            disabled={submitting || !selectedFile || !confirmedPa}
            data-testid="xray-upload-submit"
          >
            {submitLabel}
          </Button>
        </>
      }
    >
      <form id="xray-upload-form" onSubmit={handleSubmit} className="tm-stack">
        {errorMessage ? (
          <Alert variant="danger" data-testid="xray-upload-error">
            {errorMessage}
          </Alert>
        ) : null}

        <div className="tm-field">
          <label className="tm-label" htmlFor="xray-file-input">
            Chọn tệp ảnh X-quang (PNG / JPEG, tối đa 10 MiB)
          </label>
          <input
            ref={fileInputRef}
            id="xray-file-input"
            data-testid="xray-file-input"
            type="file"
            accept=".png,.jpg,.jpeg,image/png,image/jpeg"
            onChange={handleFileChange}
            disabled={submitting}
            className="tm-input"
          />
          {selectedFile ? (
            <p className="tm-text-muted" style={{ fontSize: '0.8125rem' }}>
              Đã chọn: <strong>{selectedFile.name}</strong> ({formatFileSize(selectedFile.size)})
            </p>
          ) : (
            <p className="tm-text-muted" style={{ fontSize: '0.8125rem' }}>
              Hệ thống sẽ tự động chuẩn hóa hướng EXIF và chuyển đổi sang PNG trước khi lưu trữ.
            </p>
          )}
        </div>

        <div className="tm-field">
          <label
            style={{
              display: 'flex',
              alignItems: 'flex-start',
              gap: '0.5rem',
              cursor: submitting ? 'not-allowed' : 'pointer',
              fontSize: '0.875rem',
              lineHeight: 1.45,
            }}
          >
            <input
              type="checkbox"
              data-testid="xray-pa-confirm"
              checked={confirmedPa}
              onChange={(event) => setConfirmedPa(event.target.checked)}
              disabled={submitting}
              style={{ marginTop: '0.2rem' }}
            />
            <span>
              Tôi xác nhận đây là ảnh X-quang ngực thẳng (PA) hợp lệ của bệnh nhân trong ca này.
            </span>
          </label>
          <p className="tm-text-muted" style={{ fontSize: '0.8125rem', marginTop: '0.25rem' }}>
            Ghi chú: Không gian X-quang chỉ hỗ trợ phân tích tham khảo cho ảnh chụp ngực thẳng (PA)
            và không tự động chẩn đoán.
          </p>
        </div>

        {mode === 'replace' ? (
          <Alert variant="warning">
            Ảnh mới chỉ thay thế được trước khi ca bắt đầu phân tích AI. Sau khi phân tích, ảnh sẽ
            được khóa để giữ tính nhất quán với kết quả.
          </Alert>
        ) : null}
      </form>
    </Modal>
  );
}
