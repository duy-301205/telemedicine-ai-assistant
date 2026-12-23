import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  getDocument,
  GlobalWorkerOptions,
  type PDFDocumentProxy,
  type RenderTask,
} from 'pdfjs-dist';
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import {
  Alert,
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
  getCitationSourceType,
  isValidSourceRect,
  readDocumentContent,
  type Citation,
  type DocumentMetadata,
} from './apiClient';

export interface ViewerCitation extends Citation {
  selectedItem?: string;
  relatedRegions?: Citation[];
}

GlobalWorkerOptions.workerSrc = workerUrl;

interface PdfViewerProps {
  caseId: string;
  document: DocumentMetadata;
  currentPage: number;
  onPageChange: (page: number) => void;
  activeCitation: ViewerCitation | null;
  onCaseLostAccess?: () => void;
}

interface ViewportSize {
  width: number;
  height: number;
}

const MIN_SCALE = 0.6;
const MAX_SCALE = 2.4;
const SCALE_STEP = 0.2;
const DEFAULT_SCALE = 1.1;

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
  const [scale, setScale] = useState(DEFAULT_SCALE);
  const [viewportSize, setViewportSize] = useState<ViewportSize | null>(null);
  const [rendering, setRendering] = useState(false);
  const [renderError, setRenderError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);
  const [renderNonce, setRenderNonce] = useState(0);
  const [stageWidth, setStageWidth] = useState<number>(0);

  // Observe container resize so responsive layout keeps PDF fitted and highlight aligned.
  useEffect(() => {
    const stageEl = stageRef.current;
    if (!stageEl || typeof ResizeObserver === 'undefined') {
      return;
    }
    const observer = new ResizeObserver((entries) => {
      const nextWidth = Math.floor(entries[0]?.contentRect.width ?? 0);
      if (nextWidth > 0) {
        setStageWidth(nextWidth);
      }
    });
    observer.observe(stageEl);
    return () => observer.disconnect();
  }, [loadingPdf, loadError, renderError]);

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
        const baseViewport = page.getViewport({ scale: 1 });
        let effectiveScale = scale;
        if (stageWidth > 0 && baseViewport.width > 0) {
          const fitScale = Math.max(MIN_SCALE * 0.5, stageWidth / baseViewport.width);
          if (fitScale < DEFAULT_SCALE) {
            effectiveScale = fitScale * (scale / DEFAULT_SCALE);
          }
        }
        const viewport = page.getViewport({ scale: effectiveScale });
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

  const activeCitationForDoc =
    activeCitation && activeCitation.document_id === docMeta.id ? activeCitation : null;

  const hasInvalidActiveCitation = Boolean(
    activeCitationForDoc &&
    (!Number.isInteger(activeCitationForDoc.page) ||
      activeCitationForDoc.page < 1 ||
      activeCitationForDoc.page > numPages ||
      !isValidSourceRect(activeCitationForDoc.rect)),
  );

  const highlights = useMemo(() => {
    if (
      !activeCitationForDoc ||
      activeCitationForDoc.page !== currentPage ||
      !viewportSize ||
      renderError ||
      !isValidSourceRect(activeCitationForDoc.rect)
    ) {
      return [];
    }
    return [activeCitationForDoc, ...(activeCitationForDoc.relatedRegions ?? [])]
      .filter(
        (c) =>
          c.document_id === activeCitationForDoc.document_id &&
          c.page === currentPage &&
          isValidSourceRect(c.rect),
      )
      .map((c) => {
        const { left, top, right, bottom } = c.rect;
        return {
          left: left * viewportSize.width,
          top: top * viewportSize.height,
          width: (right - left) * viewportSize.width,
          height: (bottom - top) * viewportSize.height,
          sourceType: getCitationSourceType(c),
        };
      });
  }, [activeCitationForDoc, currentPage, renderError, viewportSize]);

  useEffect(() => {
    if (rendering || !highlights.length) return;
    const frame = requestAnimationFrame(() => {
      highlightRef.current?.scrollIntoView?.({ block: 'center', inline: 'nearest' });
    });
    return () => cancelAnimationFrame(frame);
  }, [highlights, rendering]);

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
        {hasInvalidActiveCitation && (
          <div style={{ marginBottom: '0.75rem' }}>
            <Alert variant="warning">
              Không thể định vị vùng nguồn trích dẫn vì tọa độ hoặc số trang không hợp lệ.
            </Alert>
          </div>
        )}
        {!hasInvalidActiveCitation &&
          activeCitationForDoc &&
          activeCitationForDoc.page === currentPage && (
            <div style={{ marginBottom: '0.75rem' }} data-testid="pdf-citation-source-banner">
              <Alert
                variant={getCitationSourceType(activeCitationForDoc) === 'ocr' ? 'warning' : 'info'}
              >
                {getCitationSourceType(activeCitationForDoc) === 'ocr' ? (
                  <>
                    <strong>Nguồn OCR</strong> · Trang {activeCitationForDoc.page}: “
                    {activeCitationForDoc.source_text}” — Vui lòng đối chiếu trực tiếp với chữ trên
                    tài liệu gốc.
                  </>
                ) : (
                  <>
                    <strong>Nguồn văn bản PDF</strong> · Trang {activeCitationForDoc.page}: “
                    {activeCitationForDoc.source_text}”
                  </>
                )}
              </Alert>
            </div>
          )}
        {loadingPdf ? (
          <LoadingState message="Đang tải tài liệu PDF đã xác thực..." />
        ) : loadError ? (
          <ErrorState message={loadError} onRetry={() => setReloadNonce((n) => n + 1)} />
        ) : renderError ? (
          <ErrorState message={renderError} onRetry={() => setRenderNonce((n) => n + 1)} />
        ) : (
          <div ref={stageRef} className="tm-pdf-stage" aria-busy={rendering}>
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
              {highlights.map((highlightBox, index) => (
                <div
                  key={index}
                  ref={index === 0 ? highlightRef : undefined}
                  className={`tm-citation-highlight ${
                    highlightBox.sourceType === 'ocr' ? 'tm-citation-highlight--ocr' : ''
                  }`}
                  data-testid={index === 0 ? 'pdf-citation-highlight' : 'pdf-citation-related'}
                  data-source-type={highlightBox.sourceType}
                  aria-label={
                    highlightBox.sourceType === 'ocr'
                      ? 'Vùng nguồn OCR (đối chiếu tài liệu gốc)'
                      : 'Vùng nguồn trích dẫn'
                  }
                  title={
                    highlightBox.sourceType === 'ocr'
                      ? 'Nguồn OCR — đối chiếu trực tiếp trên ảnh tài liệu gốc'
                      : 'Nguồn văn bản PDF'
                  }
                  style={{
                    left: `${highlightBox.left}px`,
                    top: `${highlightBox.top}px`,
                    width: `${highlightBox.width}px`,
                    height: `${highlightBox.height}px`,
                  }}
                />
              ))}
            </div>
          </div>
        )}
      </CardBody>
    </Card>
  );
}
