import { StrictMode } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { TokenResponse, User } from '../authentication/apiClient';
import type { XrayAnalysis, XrayImageMetadata } from './api';
import { XrayWorkspace } from './XrayWorkspace';

const DOCTOR_USER: User = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'doctor@example.com',
  display_name: 'BS. Workspace',
  role: 'DOCTOR',
  status: 'ACTIVE',
  must_change_password: false,
};

const TOKEN: TokenResponse = {
  session_id: 'sess-ws',
  access_token: 'synthetic-jwt',
  token_type: 'Bearer',
  expires_in: 900,
  must_change_password: false,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

function makeImage(imageId: string, width = 512, height = 640): XrayImageMetadata {
  return {
    imageId,
    mediaType: 'image/png',
    sizeBytes: 12345,
    width,
    height,
    paConfirmed: true,
    uploadedAt: '2026-12-06T08:00:00Z',
    uploadedBy: DOCTOR_USER.id,
    sourceOrientation: 1,
  };
}

function makeAnalysis(imageId: string, status: XrayAnalysis['status']): XrayAnalysis {
  const provider = { kind: 'mock' as const, id: 'mock-cxr-v1', version: '1.0.0' };
  if (status === 'not_started') {
    return { imageId, status: 'not_started' };
  }
  if (status === 'in_progress') {
    return { imageId, status: 'in_progress', provider };
  }
  if (status === 'no_fixture') {
    return { imageId, status: 'no_fixture', provider, processedAt: '2026-12-06T08:01:00Z' };
  }
  if (status === 'failed') {
    return {
      imageId,
      status: 'failed',
      provider,
      processedAt: '2026-12-06T08:01:00Z',
      error: { code: 'PROCESSING_UNAVAILABLE', retryable: true },
    };
  }
  return {
    imageId,
    status: 'succeeded',
    provider,
    processedAt: '2026-12-06T08:01:00Z',
    predictions: [
      {
        label: 'Cardiomegaly',
        score: 0.78,
        rois: [{ id: 'roi-1', x: 0.3, y: 0.44, width: 0.38, height: 0.3 }],
      },
      { label: 'Pleural Effusion', score: 0.64, rois: [] },
      { label: 'Lung Opacity', score: 0.15, rois: [] },
    ],
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe('XrayWorkspace & XrayUploadDialog', () => {
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;

  beforeEach(() => {
    let counter = 0;
    URL.createObjectURL = vi.fn(() => `blob:ws-${++counter}`);
    URL.revokeObjectURL = vi.fn();
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
        unobserve() {}
      },
    );
    sessionStorage.setItem('telemedicine_ai.refresh_token', 'rt-ws');
    sessionStorage.setItem('telemedicine_ai.auth_user', JSON.stringify(DOCTOR_USER));
  });

  afterEach(() => {
    URL.createObjectURL = originalCreateObjectURL;
    URL.revokeObjectURL = originalRevokeObjectURL;
    sessionStorage.clear();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('loads empty state, validates PA confirmation, uploads image, never auto-runs analysis, and locks replace after analysis', async () => {
    let currentImage: XrayImageMetadata | null = null;
    let currentAnalysis: XrayAnalysis | null = null;
    let processCalls = 0;

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method ?? 'GET').toUpperCase();
        if (url.endsWith('/api/auth/refresh')) {
          return jsonResponse(TOKEN);
        }
        if (url.endsWith('/api/auth/me')) {
          return jsonResponse(DOCTOR_USER);
        }
        if (url.endsWith('/api/medical-record/cases/case-1/xray') && method === 'GET') {
          return jsonResponse({ image: currentImage });
        }
        if (url.endsWith('/api/medical-record/cases/case-1/xray') && method === 'POST') {
          currentImage = makeImage('img-1');
          currentAnalysis = makeAnalysis('img-1', 'not_started');
          return jsonResponse({ image: currentImage }, 201);
        }
        if (url.endsWith('/api/medical-record/cases/case-1/xray/img-1') && method === 'PUT') {
          currentImage = makeImage('img-2', 480, 640);
          currentAnalysis = makeAnalysis('img-2', 'not_started');
          return jsonResponse({ image: currentImage }, 200);
        }
        if (url.includes('/content')) {
          return new Response(new Uint8Array([137, 80, 78, 71]), {
            status: 200,
            headers: { 'Content-Type': 'image/png' },
          });
        }
        if (url.endsWith('/analysis') && method === 'POST') {
          processCalls += 1;
          currentAnalysis = makeAnalysis(currentImage!.imageId, 'succeeded');
          return jsonResponse(currentAnalysis, 200);
        }
        if (url.endsWith('/analysis') && method === 'GET') {
          return jsonResponse(currentAnalysis, 200);
        }
        return jsonResponse({}, 404);
      }),
    );

    render(
      <AuthProvider>
        <XrayWorkspace caseId="case-1" />
      </AuthProvider>,
    );

    fireEvent.click(await screen.findByTestId('xray-empty-upload-btn'));
    const submitBtn = screen.getByTestId('xray-upload-submit');
    expect(submitBtn).toBeDisabled();

    const fileInput = screen.getByTestId('xray-file-input');
    const file = new File([new Uint8Array([137, 80, 78, 71])], 'cxr.png', { type: 'image/png' });
    fireEvent.change(fileInput, { target: { files: [file] } });
    expect(submitBtn).toBeDisabled();

    fireEvent.click(screen.getByTestId('xray-pa-confirm'));
    expect(submitBtn).toBeEnabled();
    fireEvent.click(submitBtn);

    await screen.findByAltText('Ảnh X-quang ngực thẳng của ca bệnh');
    expect(processCalls).toBe(0);
    expect(screen.getByTestId('xray-open-replace-btn')).toBeEnabled();

    fireEvent.click(screen.getByTestId('xray-open-replace-btn'));
    const file2 = new File([new Uint8Array([137, 80, 78, 71])], 'cxr2.png', { type: 'image/png' });
    fireEvent.change(screen.getByTestId('xray-file-input'), { target: { files: [file2] } });
    fireEvent.click(screen.getByTestId('xray-pa-confirm'));
    fireEvent.click(screen.getByTestId('xray-upload-submit'));

    await waitFor(() => {
      expect(screen.getAllByText(/480 × 640 px/).length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole('button', { name: 'Chạy phân tích Mock AI' }));
    await screen.findAllByText('Cardiomegaly');
    expect(processCalls).toBe(1);
    expect(screen.getByTestId('xray-open-replace-btn')).toBeDisabled();
    expect(screen.getByTestId('xray-replace-locked-badge')).toBeInTheDocument();
  });

  it('prevents stale callbacks across A -> B -> A and pending analyze from A overwriting B, and works under StrictMode', async () => {
    const imgA = makeImage('img-A', 512, 640);
    const imgB = makeImage('img-B', 480, 640);
    const pendingProcessA = deferred<Response>();

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method ?? 'GET').toUpperCase();
        if (url.endsWith('/api/auth/refresh')) {
          return jsonResponse(TOKEN);
        }
        if (url.endsWith('/api/auth/me')) {
          return jsonResponse(DOCTOR_USER);
        }
        if (url.endsWith('/api/medical-record/cases/case-A/xray') && method === 'GET') {
          return jsonResponse({ image: imgA });
        }
        if (url.endsWith('/api/medical-record/cases/case-B/xray') && method === 'GET') {
          return jsonResponse({ image: imgB });
        }
        if (url.includes('/content')) {
          return new Response(new Uint8Array([137, 80, 78, 71]), {
            status: 200,
            headers: { 'Content-Type': 'image/png' },
          });
        }
        if (
          url.endsWith('/api/medical-record/cases/case-A/xray/img-A/analysis') &&
          method === 'POST'
        ) {
          return pendingProcessA.promise;
        }
        if (
          url.endsWith('/api/medical-record/cases/case-A/xray/img-A/analysis') &&
          method === 'GET'
        ) {
          return jsonResponse(makeAnalysis('img-A', 'not_started'));
        }
        if (url.endsWith('/api/medical-record/cases/case-B/xray/img-B/analysis')) {
          return jsonResponse(makeAnalysis('img-B', 'no_fixture'));
        }
        return jsonResponse({}, 404);
      }),
    );

    const { rerender, unmount } = render(
      <StrictMode>
        <AuthProvider>
          <XrayWorkspace caseId="case-A" />
        </AuthProvider>
      </StrictMode>,
    );

    await screen.findByRole('button', { name: 'Chạy phân tích Mock AI' });
    fireEvent.click(screen.getByRole('button', { name: 'Chạy phân tích Mock AI' }));

    rerender(
      <StrictMode>
        <AuthProvider>
          <XrayWorkspace caseId="case-B" />
        </AuthProvider>
      </StrictMode>,
    );

    await screen.findByText(/Ảnh chưa được Mock AI hỗ trợ/i);
    expect(screen.getAllByText(/480 × 640 px/).length).toBeGreaterThan(0);

    pendingProcessA.resolve(jsonResponse(makeAnalysis('img-A', 'succeeded')));
    await waitFor(() => {
      expect(screen.getByText(/Ảnh chưa được Mock AI hỗ trợ/i)).toBeInTheDocument();
      expect(screen.queryByText('Cardiomegaly')).not.toBeInTheDocument();
    });

    rerender(
      <StrictMode>
        <AuthProvider>
          <XrayWorkspace caseId="case-A" />
        </AuthProvider>
      </StrictMode>,
    );

    await waitFor(() => {
      expect(screen.getAllByText(/512 × 640 px/).length).toBeGreaterThan(0);
    });

    unmount();
  });
});
