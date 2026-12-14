import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  getDocument,
  GlobalWorkerOptions,
  type PDFDocumentProxy,
  type RenderTask,
} from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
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
  formatMedicalRecordError,
  readDocumentContent,
  type Citation,
  type DocumentMetadata,
} from './apiClient';

GlobalWorkerOptions.workerSrc = workerUrl;

interface PdfViewerProps {
  caseId: string;
  document: DocumentMetadata;
  currentPage: number;
  onPageChange: (page: number) => void;
  activeCitation: Citation | null;
  onCaseLostAccess?: () => void;
}

interface ViewportSize {
  width: number;
  height: number;
}

const MIN_SCALE = 0.6;
const MAX_SCALE = 2.4;
const SCALE_STEP = 0.2;

export function PdfViewer({
  caseId,
  document: docMeta,
  currentPage,
  onPageChange,
  activeCitation,
  onCaseLostAccess,
}: PdfViewerProps) {
  const { authorizedRequest } = useAuth();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const highlightRef = useRef<HTMLDivElement | null>(null);
  const pdfDocRef = useRef<PDFDocumentProxy | null>(null);
  const renderTaskRef = useRef<RenderTask | null>(null);

  const [pdfReady, setPdfReady] = useState(false);
  const [loadingPdf, setLoadingPdf] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [numPages, setNumPages] = useState(docMeta.page_count);
  const [scale, setScale] = useState(1.1);
  const [viewportSize, setViewportSize] = useState<ViewportSize | null>(null);
  const [rendering, setRendering] = useState(false);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);
  const [renderNonce, setRenderNonce] = useState(0);
  const [stageWidth, setStageWidth] = useState<number>(0);

  // Observe container resize so responsive layout keeps highlight aligned.
  useEffect(() => {
    const stageEl = stageRef.current;
    if (!stageEl || typeof ResizeObserver === 'undefined') {
      return;
    }
    const observer = new ResizeObserver((entries) => {
      const nextWidth = Math.round(entries[0]?.contentRect.width ?? 0);
      if (nextWidth > 0) {
        setStageWidth(nextWidth);
      }
    });
    observer.observe(stageEl);
    return () => observer.disconnect();
  }, []);

  // Load authenticated PDF bytes and initialize PDF.js document.
  useEffect(() => {
    const abortController = new AbortController();
    let cancelled = false;
    let activeLoadingTask: ReturnType<typeof getDocument> | null = null;

    const load = async () => {
      setLoadingPdf(true);
      setPdfReady(false);
      setLoadError(null);
      setRenderError(null);
      setViewportSize(null);
      try {
        const bytes = await authorizedRequest((token) =>
          readDocumentContent(token, caseId, docMeta.id, {
            signal: abortController.signal,
          }),
        );
        if (cancelled) {
          return;
        }
        const loadingTask = getDocument({ data: bytes.slice() });
        activeLoadingTask = loadingTask;
        const pdfDoc = await loadingTask.promise;
        if (cancelled) {
          await pdfDoc.cleanup();
          await loadingTask.destroy();
          return;
        }
        pdfDocRef.current = pdfDoc;
        setNumPages(pdfDoc.numPages);
        setPdfReady(true);
      } catch (err: unknown) {
        if (cancelled || (err instanceof Error && err.name === 'AbortError')) {
          return;
        }
        if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
          onCaseLostAccess?.();
          return;
        }
        setLoadError(formatMedicalRecordError(err));
      } finally {
        if (!cancelled) {
          setLoadingPdf(false);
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
      abortController.abort();
      if (renderTaskRef.current) {
        renderTaskRef.current.cancel();
        renderTaskRef.current = null;
      }
      if (activeLoadingTask) {
        void activeLoadingTask.destroy();
      }
      if (pdfDocRef.current) {
        void pdfDocRef.current.cleanup();
        pdfDocRef.current = null;
      }
    };
  }, [authorizedRequest, caseId, docMeta.id, onCaseLostAccess, reloadNonce]);

  // Render current page whenever page, zoom scale, or stage width updates.
  useEffect(() => {
    const pdfDoc = pdfDocRef.current;
    const canvas = canvasRef.current;
    if (!pdfReady || !pdfDoc || !canvas) {
      return;
    }

    let cancelled = false;
    setRendering(true);
    setRenderError(null);

    if (renderTaskRef.current) {
      renderTaskRef.current.cancel();
      renderTaskRef.current = null;
    }

    const renderPage = async () => {
      try {
        const page = await pdfDoc.getPage(currentPage);
        if (cancelled) {
          return;
        }
        const viewport = page.getViewport({ scale });
        const dpr = typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1;

        canvas.width = Math.max(1, Math.floor(viewport.width * dpr));
        canvas.height = Math.max(1, Math.floor(viewport.height * dpr));
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;

        const context = canvas.getContext('2d');
        if (!context) {
          throw new Error('Canvas 2D context unavailable');
        }
        context.setTransform(dpr, 0, 0, dpr, 0, 0);

        const task = page.render({
          canvas,
          canvasContext: context,
          viewport,
        });
        renderTaskRef.current = task;
        await task.promise;
        if (cancelled) {
          return;
        }
        setViewportSize({ width: viewport.width, height: viewport.height });
      } catch (err: unknown) {
        if (cancelled) {
          return;
        }
        if (err instanceof Error && err.name === 'RenderingCancelledException') {
          return;
        }
        setViewportSize(null);
        setRenderError('Không thể hiển thị trang PDF này. Vui lòng thử lại.');
      } finally {
        if (!cancelled) {
          setRendering(false);
        }
      }
    };

    void renderPage();

    return () => {
      cancelled = true;
      if (renderTaskRef.current) {
        renderTaskRef.current.cancel();
        renderTaskRef.current = null;
      }
    };
  }, [pdfReady, currentPage, scale, stageWidth, renderNonce]);

  const highlightBox = useMemo(() => {
    if (
      !activeCitation ||
      activeCitation.document_id !== docMeta.id ||
      activeCitation.page !== currentPage ||
      !viewportSize ||
      renderError
    ) {
      return null;
    }
    const { left, top, right, bottom } = activeCitation.rect;
    if (
      !Number.isFinite(left) ||
      !Number.isFinite(top) ||
      !Number.isFinite(right) ||
      !Number.isFinite(bottom) ||
      left < 0 ||
      top < 0 ||
      right > 1 ||
      bottom > 1 ||
      left >= right ||
      top >= bottom
    ) {
      return null;
    }
    return {
      left: left * viewportSize.width,
      top: top * viewportSize.height,
      width: (right - left) * viewportSize.width,
      height: (bottom - top) * viewportSize.height,
    };
  }, [activeCitation, currentPage, docMeta.id, renderError, viewportSize]);

  // Scroll highlighted region into view after target page finishes rendering.
  useEffect(() => {
    if (highlightBox && !rendering && highlightRef.current) {
      highlightRef.current.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
    }
  }, [highlightBox, rendering]);

  const handleZoom = useCallback((delta: number) => {
    setScale((prev) => {
      const next = Math.round((prev + delta) * 10) / 10;
      return Math.min(MAX_SCALE, Math.max(MIN_SCALE, next));
    });
  }, []);

  return (
    <Card>
      <CardHeader
        title="Tài liệu PDF gốc"
        subtitle={`${docMeta.original_filename} · ${(docMeta.size_bytes / 1024).toFixed(1)} KiB`}
        actions={<Badge variant="neutral">{numPages} trang</Badge>}
      />
      <div className="tm-pdf-toolbar">
        <div className="tm-pdf-toolbar__group">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={loadingPdf || currentPage <= 1}
            onClick={() => onPageChange(Math.max(1, currentPage - 1))}
          >
            Trang trước
          </Button>
          <span style={{ fontSize: 'var(--text-sm)' }} aria-live="polite">
            Trang {currentPage} / {numPages}
          </span>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={loadingPdf || currentPage >= numPages}
            onClick={() => onPageChange(Math.min(numPages, currentPage + 1))}
          >
            Trang sau
          </Button>
        </div>

        <div className="tm-pdf-toolbar__group">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            aria-label="Thu nhỏ"
            disabled={loadingPdf || scale <= MIN_SCALE}
            onClick={() => handleZoom(-SCALE_STEP)}
          >
            −
          </Button>
          <span style={{ fontSize: 'var(--text-sm)', minWidth: '3.2rem', textAlign: 'center' }}>
            {Math.round(scale * 100)}%
          </span>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            aria-label="Phóng to"
            disabled={loadingPdf || scale >= MAX_SCALE}
            onClick={() => handleZoom(SCALE_STEP)}
          >
            +
          </Button>
        </div>
      </div>

      <CardBody>
        {loadingPdf ? (
          <LoadingState message="Đang tải tài liệu PDF đã xác thực..." />
        ) : loadError ? (
          <ErrorState message={loadError} onRetry={() => setReloadNonce((n) => n + 1)} />
        ) : renderError ? (
          <ErrorState message={renderError} onRetry={() => setRenderNonce((n) => n + 1)} />
        ) : (
          <div ref={stageRef} className="tm-pdf-stage">
            <div
              className="tm-pdf-page-frame"
              style={
                viewportSize
                  ? { width: `${viewportSize.width}px`, height: `${viewportSize.height}px` }
                  : undefined
              }
            >
              <canvas
                ref={canvasRef}
                className="tm-pdf-canvas"
                aria-label={`Trang ${currentPage} PDF`}
              />
              {highlightBox && (
                <div
                  ref={highlightRef}
                  className="tm-citation-highlight"
                  data-testid="pdf-citation-highlight"
                  aria-label="Vùng nguồn trích dẫn"
                  style={{
                    left: `${highlightBox.left}px`,
                    top: `${highlightBox.top}px`,
                    width: `${highlightBox.width}px`,
                    height: `${highlightBox.height}px`,
                  }}
                />
              )}
            </div>
          </div>
        )}
      </CardBody>
    </Card>
  );
}
