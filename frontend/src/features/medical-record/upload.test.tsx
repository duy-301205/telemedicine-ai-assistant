import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { TokenResponse, User } from '../authentication/apiClient';
import { DocumentUpload } from './DocumentUpload';
import { FIXTURE_CASE_ID, FIXTURE_DOCUMENT } from './fixtures';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

const DOCTOR_USER: User = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'doctor@example.com',
  display_name: 'BS. Upload',
  role: 'DOCTOR',
  status: 'ACTIVE',
  must_change_password: false,
};

function createAuthFetch(
  onUpload: (url: string, init?: RequestInit) => Response | Promise<Response>,
) {
  const token: TokenResponse = {
    session_id: 'sess-u',
    access_token: 'synthetic-jwt',
    token_type: 'Bearer',
    expires_in: 900,
    must_change_password: false,
  };
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    if (url === '/api/auth/refresh') {
      return jsonResponse(token);
    }
    if (url === '/api/auth/me') {
      return jsonResponse(DOCTOR_USER);
    }
    return onUpload(url, init);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

describe('Medical Record DocumentUpload (T016)', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('rejects non-PDF files on the client and uploads valid PDF bytes', async () => {
    const onUploaded = vi.fn();
    const onRefreshCase = vi.fn().mockResolvedValue(undefined);
    const fetchFn = createAuthFetch((url, init) => {
      expect(url).toBe(`/api/medical-record/cases/${FIXTURE_CASE_ID}/documents`);
      const headers = new Headers(init?.headers);
      expect(headers.get('Content-Type')).toBe('application/pdf');
      expect(headers.get('X-CSRF-Protection')).toBe('1');
      expect(headers.get('X-Original-Filename')).toBe('valid.pdf');
      return jsonResponse(FIXTURE_DOCUMENT, 201);
    });

    render(
      <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
        <DocumentUpload
          caseId={FIXTURE_CASE_ID}
          onUploaded={onUploaded}
          onRefreshCase={onRefreshCase}
        />
      </AuthProvider>,
    );

    const input = await screen.findByLabelText('Chọn tệp PDF hồ sơ');
    const badFile = new File(['not a pdf'], 'fake.pdf', { type: 'application/pdf' });
    fireEvent.change(input, { target: { files: [badFile] } });
    expect(await screen.findByText('Nội dung tệp không phải PDF hợp lệ.')).toBeInTheDocument();

    const goodFile = new File(['%PDF-1.7\n%synthetic'], 'valid.pdf', {
      type: 'application/pdf',
    });
    fireEvent.change(input, { target: { files: [goodFile] } });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Tải lên PDF' })).not.toBeDisabled();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Tải lên PDF' }));
    await waitFor(() => {
      expect(onUploaded).toHaveBeenCalledWith(FIXTURE_DOCUMENT);
    });
  });

  it('refreshes case details when upload returns 409 DOCUMENT_ALREADY_EXISTS', async () => {
    const onUploaded = vi.fn();
    const onRefreshCase = vi.fn().mockResolvedValue(undefined);
    const fetchFn = createAuthFetch(() =>
      jsonResponse({ code: 'DOCUMENT_ALREADY_EXISTS', message: 'Exists' }, 409),
    );

    render(
      <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
        <DocumentUpload
          caseId={FIXTURE_CASE_ID}
          onUploaded={onUploaded}
          onRefreshCase={onRefreshCase}
        />
      </AuthProvider>,
    );

    const input = await screen.findByLabelText('Chọn tệp PDF hồ sơ');
    const goodFile = new File(['%PDF-1.7\n%synthetic'], 'valid.pdf', {
      type: 'application/pdf',
    });
    fireEvent.change(input, { target: { files: [goodFile] } });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Tải lên PDF' })).not.toBeDisabled();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Tải lên PDF' }));
    await waitFor(() => {
      expect(onRefreshCase).toHaveBeenCalled();
    });
    expect(
      screen.getByText('Ca bệnh này đã có hồ sơ PDF. Hệ thống chỉ lưu một PDF cho mỗi ca.'),
    ).toBeInTheDocument();
  });

  it('does not invoke callbacks if unmounted while upload is pending', async () => {
    const onUploaded = vi.fn();
    const onRefreshCase = vi.fn().mockResolvedValue(undefined);
    const onCaseLostAccess = vi.fn();

    let resolveUpload!: (res: Response) => void;
    const uploadDeferred = new Promise<Response>((resolve) => {
      resolveUpload = resolve;
    });

    const fetchFn = createAuthFetch(() => uploadDeferred);

    const { unmount } = render(
      <AuthProvider fetchFn={fetchFn as unknown as typeof fetch}>
        <DocumentUpload
          caseId={FIXTURE_CASE_ID}
          onUploaded={onUploaded}
          onRefreshCase={onRefreshCase}
          onCaseLostAccess={onCaseLostAccess}
        />
      </AuthProvider>,
    );

    const input = await screen.findByLabelText('Chọn tệp PDF hồ sơ');
    const goodFile = new File(['%PDF-1.7\n%synthetic'], 'valid.pdf', {
      type: 'application/pdf',
    });
    fireEvent.change(input, { target: { files: [goodFile] } });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Tải lên PDF' })).not.toBeDisabled();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Tải lên PDF' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Đang tải lên...' })).toBeDisabled();
    });

    unmount();
    resolveUpload(jsonResponse(FIXTURE_DOCUMENT, 201));
    await Promise.resolve();

    expect(onUploaded).not.toHaveBeenCalled();
    expect(onRefreshCase).not.toHaveBeenCalled();
    expect(onCaseLostAccess).not.toHaveBeenCalled();
  });
});
