import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { Alert, Button, Card, CardBody, CardHeader } from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  formatMedicalRecordError,
  MAX_PDF_BYTES,
  uploadDocument,
  type DocumentMetadata,
} from './apiClient';

interface DocumentUploadProps {
  caseId: string;
  onUploaded: (document: DocumentMetadata) => void;
  onRefreshCase: () => Promise<void>;
  onCaseLostAccess?: () => void;
}

async function validateClientPdfFile(file: File): Promise<string | null> {
  if (!file.name.trim()) {
    return 'Tên tệp không hợp lệ.';
  }
  if (file.size <= 0) {
    return 'Tệp PDF rỗng. Vui lòng chọn tệp hợp lệ.';
  }
  if (file.size > MAX_PDF_BYTES) {
    return 'Dung lượng PDF vượt quá giới hạn tối đa 10 MiB.';
  }
  const hasPdfExt = file.name.toLowerCase().endsWith('.pdf');
  if (file.type && file.type !== 'application/pdf') {
    return 'Chỉ chấp nhận tệp PDF (application/pdf).';
  }
  if (!file.type && !hasPdfExt) {
    return 'Vui lòng chọn tệp có định dạng .pdf.';
  }
  try {
    const headerSlice = await file.slice(0, 5).arrayBuffer();
    const headerText = new TextDecoder('ascii').decode(headerSlice);
    if (!headerText.startsWith('%PDF-')) {
      return 'Nội dung tệp không phải PDF hợp lệ.';
    }
  } catch {
    return 'Không thể đọc tệp đã chọn. Vui lòng chọn lại.';
  }
  return null;
}

export function DocumentUpload({
  caseId,
  onUploaded,
  onRefreshCase,
  onCaseLostAccess,
}: DocumentUploadProps) {
  const { authorizedRequest } = useAuth();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const activeCaseIdRef = useRef<string>(caseId);
  const mountedRef = useRef(true);

  useEffect(() => {
    activeCaseIdRef.current = caseId;
  }, [caseId]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const handleFileChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    setSubmitError(null);
    if (!file) {
      setSelectedFile(null);
      setValidationError(null);
      return;
    }
    const clientError = await validateClientPdfFile(file);
    if (clientError) {
      setSelectedFile(null);
      setValidationError(clientError);
      return;
    }
    setValidationError(null);
    setSelectedFile(file);
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!selectedFile || uploading) {
      return;
    }
    const clientError = await validateClientPdfFile(selectedFile);
    if (clientError) {
      setValidationError(clientError);
      return;
    }

    const targetCaseId = caseId;
    setUploading(true);
    setSubmitError(null);
    try {
      const metadata = await authorizedRequest((token) =>
        uploadDocument(token, targetCaseId, selectedFile, selectedFile.name),
      );
      if (
        !mountedRef.current ||
        activeCaseIdRef.current !== targetCaseId ||
        metadata.case_id !== targetCaseId
      ) {
        return;
      }
      setSelectedFile(null);
      if (inputRef.current) {
        inputRef.current.value = '';
      }
      onUploaded(metadata);
    } catch (error: unknown) {
      if (!mountedRef.current || activeCaseIdRef.current !== targetCaseId) {
        return;
      }
      if (error instanceof ApiClientError && (error.status === 404 || error.status === 403)) {
        onCaseLostAccess?.();
        return;
      }
      if (
        error instanceof ApiClientError &&
        (error.code === 'DOCUMENT_ALREADY_EXISTS' ||
          error.category === 'network' ||
          error.category === 'timeout' ||
          error.status === 503)
      ) {
        await onRefreshCase();
        if (!mountedRef.current || activeCaseIdRef.current !== targetCaseId) {
          return;
        }
      }
      setSubmitError(formatMedicalRecordError(error));
    } finally {
      if (mountedRef.current && activeCaseIdRef.current === targetCaseId) {
        setUploading(false);
      }
    }
  };

  return (
    <Card>
      <CardHeader
        title="Tải lên hồ sơ bệnh án PDF"
        subtitle="Mỗi ca lưu tối đa 1 tệp PDF (1–2 trang, tối đa 10 MiB). Tệp được lưu riêng tư theo ca."
      />
      <CardBody>
        <form
          onSubmit={(e) => void handleSubmit(e)}
          style={{ display: 'flex', flexDirection: 'column', gap: '1rem', maxWidth: '34rem' }}
        >
          {validationError && <Alert variant="danger">{validationError}</Alert>}
          {submitError && <Alert variant="danger">{submitError}</Alert>}

          <div>
            <label htmlFor="medical-pdf-input" className="tm-label">
              Chọn tệp PDF hồ sơ
            </label>
            <input
              ref={inputRef}
              id="medical-pdf-input"
              type="file"
              accept="application/pdf,.pdf"
              disabled={uploading}
              onChange={(e) => void handleFileChange(e)}
              style={{ marginTop: '0.35rem', display: 'block', width: '100%' }}
            />
          </div>

          {selectedFile && (
            <div className="tm-text-muted" style={{ fontSize: 'var(--text-sm)' }}>
              Đã chọn: <strong>{selectedFile.name}</strong> ({(selectedFile.size / 1024).toFixed(1)}{' '}
              KiB)
            </div>
          )}

          <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
            <Button type="submit" disabled={!selectedFile || uploading}>
              {uploading ? 'Đang tải lên...' : 'Tải lên PDF'}
            </Button>
          </div>
        </form>
      </CardBody>
    </Card>
  );
}
