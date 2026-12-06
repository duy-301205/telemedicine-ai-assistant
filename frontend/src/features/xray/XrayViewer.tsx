import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react';
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorState,
  LoadingState,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  formatXrayError,
  readXrayImageContent,
  type XrayImageMetadata,
  type XrayLabel,
  type XrayPrediction,
} from './api';
import { clampPan, computeFitRect, mapRoiToFitBox } from './roi';

export interface XrayViewerProps {
  caseId: string;
  image: XrayImageMetadata;
  predictions: XrayPrediction[] | null;
  selectedLabel: XrayLabel | null;
  onSelectLabel: (label: XrayLabel | null) => void;
  onCaseLostAccess?: () => void;
}

const MIN_ZOOM = 1;
const MAX_ZOOM = 4;
const ZOOM_STEP = 0.5;
const PAN_KEY_STEP = 32;

export function XrayViewer({
  caseId,
  image,
  predictions,
  selectedLabel,
  onSelectLabel,
  onCaseLostAccess,
}: XrayViewerProps) {
  const { status: authStatus, authorizedRequest } = useAuth();
  const stageRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
  } | null>(null);

  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  const [stageSize, setStageSize] = useState<{ width: number; height: number }>({
    width: 600,
    height: 500,
  });
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 });

  // Observe stage container dimensions and reset zoom/pan on resize.
  useEffect(() => {
    const el = stageRef.current;
    if (!el) {
      return undefined;
    }
    const updateSize = (w: number, h: number) => {
      if (w > 0 && h > 0) {
        setStageSize((prev) => {
          if (prev.width === w && prev.height === h) {
            return prev;
          }
          return { width: w, height: h };
        });
        setZoom(1);
        setPan({ x: 0, y: 0 });
      }
    };
    const rect = el.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      updateSize(Math.round(rect.width), Math.round(rect.height));
    }
    if (typeof ResizeObserver === 'undefined') {
      return undefined;
    }
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) {
        return;
      }
      updateSize(Math.round(entry.contentRect.width), Math.round(entry.contentRect.height));
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [objectUrl]);

  // Fetch authenticated PNG bytes and manage Object URL lifecycle safely.
  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    const controller = new AbortController();
    let cancelled = false;
    let createdUrl: string | null = null;

    const load = async () => {
      setLoading(true);
      setLoadError(null);
      setObjectUrl(null);
      setZoom(1);
      setPan({ x: 0, y: 0 });
      try {
        const blob = await authorizedRequest((token) =>
          readXrayImageContent(token, caseId, image.imageId, {
            signal: controller.signal,
          }),
        );
        if (cancelled) {
          return;
        }
        createdUrl = URL.createObjectURL(blob);
        setObjectUrl(createdUrl);
      } catch (err: unknown) {
        if (cancelled || (err instanceof Error && err.name === 'AbortError')) {
          return;
        }
        if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
          onCaseLostAccess?.();
          return;
        }
        setLoadError(formatXrayError(err));
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    void Promise.resolve().then(() => {
      if (!cancelled) {
        return load();
      }
      return undefined;
    });

    return () => {
      cancelled = true;
      controller.abort();
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [authStatus, authorizedRequest, caseId, image.imageId, onCaseLostAccess, reloadNonce]);

  const fitRect = useMemo(
    () => computeFitRect(image.width, image.height, stageSize.width, stageSize.height),
    [image.height, image.width, stageSize.height, stageSize.width],
  );

  const applyZoom = useCallback(
    (delta: number) => {
      setZoom((prev) => {
        const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round((prev + delta) * 10) / 10));
        setPan((currentPan) =>
          clampPan(currentPan.x, currentPan.y, fitRect, next, stageSize.width, stageSize.height),
        );
        return next;
      });
    },
    [fitRect, stageSize.height, stageSize.width],
  );

  const resetView = useCallback(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, []);

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (zoom <= 1) {
      return;
    }
    dragRef.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      originX: pan.x,
      originY: pan.y,
    };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== event.pointerId) {
      return;
    }
    const nextX = drag.originX + (event.clientX - drag.startX);
    const nextY = drag.originY + (event.clientY - drag.startY);
    setPan(clampPan(nextX, nextY, fitRect, zoom, stageSize.width, stageSize.height));
  };

  const handlePointerUp = (event: PointerEvent<HTMLDivElement>) => {
    if (dragRef.current?.pointerId === event.pointerId) {
      dragRef.current = null;
      event.currentTarget.releasePointerCapture?.(event.pointerId);
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === '+' || event.key === '=') {
      event.preventDefault();
      applyZoom(ZOOM_STEP);
    } else if (event.key === '-') {
      event.preventDefault();
      applyZoom(-ZOOM_STEP);
    } else if (event.key === '0') {
      event.preventDefault();
      resetView();
    } else if (zoom > 1) {
      let dx = 0;
      let dy = 0;
      if (event.key === 'ArrowLeft') dx = PAN_KEY_STEP;
      if (event.key === 'ArrowRight') dx = -PAN_KEY_STEP;
      if (event.key === 'ArrowUp') dy = PAN_KEY_STEP;
      if (event.key === 'ArrowDown') dy = -PAN_KEY_STEP;
      if (dx !== 0 || dy !== 0) {
        event.preventDefault();
        setPan((prev) =>
          clampPan(prev.x + dx, prev.y + dy, fitRect, zoom, stageSize.width, stageSize.height),
        );
      }
    }
  };

  const rois = useMemo(() => {
    if (!predictions) {
      return [];
    }
    return predictions.flatMap((prediction) =>
      prediction.rois.map((roi) => ({
        label: prediction.label,
        roi,
        box: mapRoiToFitBox(roi, fitRect),
        active: selectedLabel === prediction.label,
      })),
    );
  }, [fitRect, predictions, selectedLabel]);

  return (
    <Card>
      <CardHeader
        title="Ảnh X-quang ngực thẳng (PA)"
        subtitle={`${image.width} × ${image.height} px · ${(image.sizeBytes / 1024).toFixed(1)} KiB · Orientation gốc: ${image.sourceOrientation}`}
        actions={<Badge variant="neutral">{image.mediaType}</Badge>}
      />

      <div className="tm-pdf-toolbar">
        <div className="tm-pdf-toolbar__group">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            aria-label="Thu nhỏ ảnh X-quang"
            disabled={loading || zoom <= MIN_ZOOM}
            onClick={() => applyZoom(-ZOOM_STEP)}
          >
            −
          </Button>
          <span
            style={{ fontSize: 'var(--text-sm)', minWidth: '3.2rem', textAlign: 'center' }}
            data-testid="xray-zoom-level"
          >
            {Math.round(zoom * 100)}%
          </span>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            aria-label="Phóng to ảnh X-quang"
            disabled={loading || zoom >= MAX_ZOOM}
            onClick={() => applyZoom(ZOOM_STEP)}
          >
            +
          </Button>
        </div>

        <div className="tm-pdf-toolbar__group">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={loading || (zoom === 1 && pan.x === 0 && pan.y === 0)}
            onClick={resetView}
          >
            Đặt lại góc nhìn
          </Button>
        </div>
      </div>

      <CardBody>
        {loading ? (
          <LoadingState message="Đang tải ảnh X-quang đã xác thực..." />
        ) : loadError ? (
          <ErrorState message={loadError} onRetry={() => setReloadNonce((n) => n + 1)} />
        ) : (
          <div
            ref={stageRef}
            className={`tm-xray-stage ${zoom > 1 ? 'tm-xray-stage--pannable' : ''}`}
            tabIndex={0}
            aria-label="Khung hiển thị ảnh X-quang, dùng phím + - 0 và mũi tên để phóng to hoặc di chuyển"
            onKeyDown={handleKeyDown}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
          >
            {objectUrl && fitRect.width > 0 && (
              <div
                className="tm-xray-transform-layer"
                data-testid="xray-transform-layer"
                style={{
                  left: `${fitRect.x}px`,
                  top: `${fitRect.y}px`,
                  width: `${fitRect.width}px`,
                  height: `${fitRect.height}px`,
                  transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                }}
              >
                <img
                  src={objectUrl}
                  alt="Ảnh X-quang ngực thẳng của ca bệnh"
                  className="tm-xray-image"
                  draggable={false}
                />
                {rois.map(({ label, roi, box, active }) => (
                  <button
                    key={roi.id}
                    type="button"
                    data-testid="xray-roi-box"
                    data-roi-id={roi.id}
                    data-roi-label={label}
                    aria-label={`Vùng ROI ${label}`}
                    aria-pressed={active}
                    className={`tm-xray-roi ${active ? 'tm-xray-roi--active' : ''}`}
                    style={{
                      left: `${box.left}px`,
                      top: `${box.top}px`,
                      width: `${box.width}px`,
                      height: `${box.height}px`,
                    }}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectLabel(active ? null : label);
                    }}
                  >
                    <span className="tm-xray-roi__tag">{label}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
