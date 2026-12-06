import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../authentication/AuthContext';
import type { TokenResponse, User } from '../authentication/apiClient';
import type { XrayImageMetadata, XrayPrediction } from './api';
import { PredictionPanel } from './PredictionPanel';
import { XrayViewer } from './XrayViewer';
import { clampPan, computeFitRect, mapRoiToFitBox } from './roi';

const DOCTOR_USER: User = {
  id: '99999999-9999-4999-8999-999999999999',
  email: 'doctor@example.com',
  display_name: 'BS. X-quang',
  role: 'DOCTOR',
  status: 'ACTIVE',
  must_change_password: false,
};

const IMAGE_512_640: XrayImageMetadata = {
  imageId: 'img-512-640',
  mediaType: 'image/png',
  sizeBytes: 20480,
  width: 512,
  height: 640,
  paConfirmed: true,
  uploadedAt: '2026-12-06T08:00:00Z',
  uploadedBy: DOCTOR_USER.id,
  sourceOrientation: 1,
};

const PREDICTIONS: XrayPrediction[] = [
  {
    label: 'Cardiomegaly',
    score: 0.78,
    rois: [{ id: 'roi-1', x: 0.3, y: 0.44, width: 0.38, height: 0.3 }],
  },
  {
    label: 'Pleural Effusion',
    score: 0.64,
    rois: [{ id: 'roi-2', x: 0.62, y: 0.66, width: 0.22, height: 0.19 }],
  },
  {
    label: 'Lung Opacity',
    score: 0.15,
    rois: [],
  },
];

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

function setupAuthAndContentFetch(contentStatus = 200) {
  const token: TokenResponse = {
    session_id: 'sess-x',
    access_token: 'synthetic-jwt',
    token_type: 'Bearer',
    expires_in: 900,
    must_change_password: false,
  };
  sessionStorage.setItem('telemedicine_ai.refresh_token', 'rt-x');
  sessionStorage.setItem('telemedicine_ai.auth_user', JSON.stringify(DOCTOR_USER));

  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith('/api/auth/refresh')) {
      return jsonResponse(token);
    }
    if (url.endsWith('/api/auth/me')) {
      return jsonResponse(DOCTOR_USER);
    }
    if (url.includes('/content')) {
      if (contentStatus !== 200) {
        return jsonResponse(
          {
            code: contentStatus === 403 ? 'CASE_ACCESS_DENIED' : 'CASE_NOT_FOUND',
            message: 'Denied',
          },
          contentStatus,
        );
      }
      return new Response(new Uint8Array([137, 80, 78, 71]), {
        status: 200,
        headers: { 'Content-Type': 'image/png' },
      });
    }
    return jsonResponse({}, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('ROI geometry helpers', () => {
  it('computes centered aspect-preserving fit rect for portrait 512x640 and rotated 480x640', () => {
    const fitPortrait = computeFitRect(512, 640, 800, 600);
    expect(fitPortrait.width).toBeCloseTo(480, 5);
    expect(fitPortrait.height).toBeCloseTo(600, 5);
    expect(fitPortrait.x).toBeCloseTo(160, 5);
    expect(fitPortrait.y).toBeCloseTo(0, 5);

    const fitRotated = computeFitRect(480, 640, 400, 600);
    expect(fitRotated.width).toBeCloseTo(400, 5);
    expect(fitRotated.height).toBeCloseTo((400 * 640) / 480, 5);
    expect(fitRotated.x).toBeCloseTo(0, 5);
  });

  it('maps normalized ROI coordinates [0,1] accurately to stage fit box and clamps pan', () => {
    const fit = computeFitRect(512, 640, 800, 600);
    const box = mapRoiToFitBox({ id: 'r1', x: 0.3, y: 0.44, width: 0.38, height: 0.3 }, fit);
    expect(box.left).toBeCloseTo(0.3 * 480, 5);
    expect(box.top).toBeCloseTo(0.44 * 600, 5);
    expect(box.width).toBeCloseTo(0.38 * 480, 5);
    expect(box.height).toBeCloseTo(0.3 * 600, 5);

    expect(clampPan(100, -100, fit, 1, 800, 600)).toEqual({ x: 0, y: 0 });
    expect(clampPan(500, -900, fit, 2, 800, 600)).toEqual({ x: 80, y: -300 });
    // Portrait 512x640 in landscape 800x600 at zoom 1.5: X (720 <= 800) stays centered (0), Y (900 > 600) pans [-150, 150].
    expect(clampPan(100, 200, fit, 1.5, 800, 600)).toEqual({ x: 0, y: 150 });
    expect(clampPan(-100, -200, fit, 1.5, 800, 600)).toEqual({ x: 0, y: -150 });

    // Landscape 800x400 in tall 400x600 viewport at zoom 2: X (800 > 400) pans [-200, 200], Y (400 <= 600) stays centered (0).
    const fitLandscape = computeFitRect(800, 400, 400, 600);
    expect(fitLandscape).toEqual({ x: 0, y: 200, width: 400, height: 200, scale: 0.5 });
    expect(clampPan(300, 150, fitLandscape, 2, 400, 600)).toEqual({ x: 200, y: 0 });
    expect(clampPan(-300, -150, fitLandscape, 2, 400, 600)).toEqual({ x: -200, y: 0 });
  });
});

describe('XrayViewer', () => {
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;
  let resizeCallbacks: ResizeObserverCallback[] = [];

  beforeEach(() => {
    resizeCallbacks = [];
    let counter = 0;
    URL.createObjectURL = vi.fn(() => `blob:xray-${++counter}`);
    URL.revokeObjectURL = vi.fn();
    vi.stubGlobal(
      'ResizeObserver',
      class {
        cb: ResizeObserverCallback;
        constructor(cb: ResizeObserverCallback) {
          this.cb = cb;
          resizeCallbacks.push(cb);
        }
        observe(target: Element) {
          Object.defineProperty(target, 'clientWidth', { configurable: true, value: 800 });
          Object.defineProperty(target, 'clientHeight', { configurable: true, value: 600 });
          this.cb(
            [
              {
                contentRect: { width: 800, height: 600 } as DOMRectReadOnly,
                target,
              } as unknown as ResizeObserverEntry,
            ],
            this as unknown as ResizeObserver,
          );
        }
        disconnect() {}
        unobserve() {}
      },
    );
  });

  afterEach(() => {
    URL.createObjectURL = originalCreateObjectURL;
    URL.revokeObjectURL = originalRevokeObjectURL;
    sessionStorage.clear();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('loads authenticated PNG blob, renders ROIs, supports zoom/keyboard/reset, and revokes Object URL on change & unmount', async () => {
    setupAuthAndContentFetch(200);
    const onSelectLabel = vi.fn();

    const { rerender, unmount } = render(
      <AuthProvider>
        <XrayViewer
          caseId="case-1"
          image={IMAGE_512_640}
          predictions={PREDICTIONS}
          selectedLabel="Cardiomegaly"
          onSelectLabel={onSelectLabel}
        />
      </AuthProvider>,
    );

    const img = await screen.findByAltText('Ảnh X-quang ngực thẳng của ca bệnh');
    expect(img).toHaveAttribute('src', 'blob:xray-1');

    const zoomBtn = screen.getByRole('button', { name: 'Phóng to ảnh X-quang' });
    fireEvent.click(zoomBtn);
    expect(screen.getByTestId('xray-zoom-level')).toHaveTextContent('150%');

    const stage = screen.getByLabelText(/Khung hiển thị ảnh X-quang/i);
    fireEvent.keyDown(stage, { key: '+' });
    expect(screen.getByTestId('xray-zoom-level')).toHaveTextContent('200%');
    fireEvent.keyDown(stage, { key: 'ArrowLeft' });
    expect(screen.getByTestId('xray-transform-layer')).toHaveStyle({
      transform: 'translate(32px, 0px) scale(2)',
    });
    fireEvent.keyDown(stage, { key: '0' });
    expect(screen.getByTestId('xray-zoom-level')).toHaveTextContent('100%');
    expect(screen.getByTestId('xray-transform-layer')).toHaveStyle({
      transform: 'translate(0px, 0px) scale(1)',
    });

    const roiBtn = screen.getByRole('button', { name: 'Vùng ROI Pleural Effusion' });
    fireEvent.click(roiBtn);
    expect(onSelectLabel).toHaveBeenCalledWith('Pleural Effusion');

    fireEvent.click(zoomBtn);
    expect(screen.getByTestId('xray-zoom-level')).toHaveTextContent('150%');
    act(() => {
      for (const cb of resizeCallbacks) {
        cb(
          [
            {
              contentRect: { width: 500, height: 500 } as DOMRectReadOnly,
              target: stage,
            } as unknown as ResizeObserverEntry,
          ],
          {} as ResizeObserver,
        );
      }
    });
    expect(screen.getByTestId('xray-zoom-level')).toHaveTextContent('100%');

    const secondImage: XrayImageMetadata = {
      ...IMAGE_512_640,
      imageId: 'img-2',
      width: 480,
      height: 640,
    };
    rerender(
      <AuthProvider>
        <XrayViewer
          caseId="case-1"
          image={secondImage}
          predictions={[]}
          selectedLabel={null}
          onSelectLabel={onSelectLabel}
        />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByAltText('Ảnh X-quang ngực thẳng của ca bệnh')).toHaveAttribute(
        'src',
        'blob:xray-2',
      );
    });
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:xray-1');

    unmount();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:xray-2');
  });

  it('calls onCaseLostAccess when image content returns 403', async () => {
    setupAuthAndContentFetch(403);
    const onCaseLostAccess = vi.fn();

    render(
      <AuthProvider>
        <XrayViewer
          caseId="case-1"
          image={IMAGE_512_640}
          predictions={[]}
          selectedLabel={null}
          onSelectLabel={vi.fn()}
          onCaseLostAccess={onCaseLostAccess}
        />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(onCaseLostAccess).toHaveBeenCalledTimes(1);
    });
  });
});

describe('PredictionPanel', () => {
  const baseProvider = {
    kind: 'mock' as const,
    id: 'mock-cxr-v1',
    version: '1.0.0',
  };

  it('renders not_started, in_progress, succeeded, no_fixture, and failed states with 3 labels and disclaimer', () => {
    const onRun = vi.fn();
    const onRefresh = vi.fn();
    const onSelectLabel = vi.fn();

    const { rerender } = render(
      <PredictionPanel
        analysis={{ imageId: 'img-1', status: 'not_started' }}
        loading={false}
        processing={false}
        actionError={null}
        selectedLabel={null}
        onSelectLabel={onSelectLabel}
        onRun={onRun}
        onRetry={onRun}
        onRefresh={onRefresh}
      />,
    );
    expect(screen.getByText(/không áp ngưỡng dương\/âm/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Chạy phân tích Mock AI' }));
    expect(onRun).toHaveBeenCalledTimes(1);

    rerender(
      <PredictionPanel
        analysis={{ imageId: 'img-1', status: 'in_progress', provider: baseProvider }}
        loading={false}
        processing={false}
        actionError={null}
        selectedLabel={null}
        onSelectLabel={onSelectLabel}
        onRun={onRun}
        onRetry={onRun}
        onRefresh={onRefresh}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Cập nhật trạng thái' }));
    expect(onRefresh).toHaveBeenCalledTimes(1);

    rerender(
      <PredictionPanel
        analysis={{
          imageId: 'img-1',
          status: 'succeeded',
          provider: baseProvider,
          processedAt: '2026-12-06T08:01:00Z',
          predictions: PREDICTIONS,
        }}
        loading={false}
        processing={false}
        actionError={null}
        selectedLabel="Cardiomegaly"
        onSelectLabel={onSelectLabel}
        onRun={onRun}
        onRetry={onRun}
        onRefresh={onRefresh}
      />,
    );
    expect(screen.getByText('Cardiomegaly')).toBeInTheDocument();
    expect(screen.getByText('Tim to')).toBeInTheDocument();
    expect(screen.getByText('Pleural Effusion')).toBeInTheDocument();
    expect(screen.getByText('Tràn dịch màng phổi')).toBeInTheDocument();
    expect(screen.getByText('Lung Opacity')).toBeInTheDocument();
    expect(screen.getByText('Đám mờ phổi')).toBeInTheDocument();
    expect(screen.getByText('0.78')).toBeInTheDocument();
    expect(screen.getByText('Không có ROI')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Xem ROI' }));
    expect(onSelectLabel).toHaveBeenCalledWith('Pleural Effusion');

    rerender(
      <PredictionPanel
        analysis={{
          imageId: 'img-1',
          status: 'no_fixture',
          provider: baseProvider,
          processedAt: '2026-12-06T08:01:00Z',
        }}
        loading={false}
        processing={false}
        actionError={null}
        selectedLabel={null}
        onSelectLabel={onSelectLabel}
        onRun={onRun}
        onRetry={onRun}
        onRefresh={onRefresh}
      />,
    );
    expect(screen.getByText(/Ảnh chưa được Mock AI hỗ trợ/i)).toBeInTheDocument();

    rerender(
      <PredictionPanel
        analysis={{
          imageId: 'img-1',
          status: 'failed',
          provider: baseProvider,
          processedAt: '2026-12-06T08:01:00Z',
          error: {
            code: 'PROCESSING_UNAVAILABLE',
            retryable: true,
          },
        }}
        loading={false}
        processing={false}
        actionError={null}
        selectedLabel={null}
        onSelectLabel={onSelectLabel}
        onRun={onRun}
        onRetry={onRun}
        onRefresh={onRefresh}
      />,
    );
    expect(screen.getByRole('button', { name: 'Thử lại phân tích' })).toBeInTheDocument();
  });
});
