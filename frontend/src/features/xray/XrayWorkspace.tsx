import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  ErrorState,
  LoadingState,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  type XrayAnalysis,
  type XrayImageMetadata,
  type XrayImageResponse,
  type XrayLabel,
  formatXrayError,
  getCurrentXrayImage,
  getXrayAnalysis,
  processXrayAnalysis,
} from './api';
import { PredictionPanel } from './PredictionPanel';
import { XrayUploadDialog } from './XrayUploadDialog';
import { XrayViewer } from './XrayViewer';

export interface XrayWorkspaceProps {
  caseId: string;
  onCaseLostAccess?: () => void;
  requestedEvidence?: {
    imageId: string;
    attemptId: string;
    label: XrayLabel;
  } | null;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function XrayWorkspace({ caseId, onCaseLostAccess, requestedEvidence }: XrayWorkspaceProps) {
  const { status: authStatus, authorizedRequest } = useAuth();

  const [image, setImage] = useState<XrayImageMetadata | null>(null);
  const [analysis, setAnalysis] = useState<XrayAnalysis | null>(null);
  const [loading, setLoading] = useState(true);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [selectedLabel, setSelectedLabel] = useState<XrayLabel | null>(null);
  const [dialogMode, setDialogMode] = useState<'upload' | 'replace' | null>(null);
  const [trackedCaseId, setTrackedCaseId] = useState(caseId);
  const [trackedEvidenceKey, setTrackedEvidenceKey] = useState<string | null>(null);

  if (trackedCaseId !== caseId) {
    setTrackedCaseId(caseId);
    setTrackedEvidenceKey(null);
    setDialogMode(null);
    setProcessing(false);
    setLoading(true);
    setLoadError(null);
    setActionError(null);
    setSelectedLabel(null);
    setImage(null);
    setAnalysis(null);
  }

  const evidenceKey = requestedEvidence
    ? `${requestedEvidence.imageId}:${requestedEvidence.attemptId}:${requestedEvidence.label}`
    : null;
  if (
    evidenceKey !== null &&
    trackedEvidenceKey !== evidenceKey &&
    image?.imageId === requestedEvidence?.imageId &&
    analysis?.status === 'succeeded' &&
    requestedEvidence
  ) {
    setTrackedEvidenceKey(evidenceKey);
    setSelectedLabel(requestedEvidence.label);
  }

  const mountedRef = useRef(true);
  const generationRef = useRef(0);
  const activeCaseIdRef = useRef(caseId);
  const activeImageIdRef = useRef<string | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const analyzeInFlightRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortControllerRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    activeCaseIdRef.current = caseId;
  }, [caseId]);

  useEffect(() => {
    activeImageIdRef.current = image?.imageId ?? null;
  }, [image?.imageId]);

  const isCaseAccessError = (error: unknown): boolean => {
    if (!(error instanceof ApiClientError)) {
      return false;
    }
    if (error.status !== 403 && error.status !== 404) {
      return false;
    }
    return error.code !== 'XRAY_IMAGE_NOT_FOUND' && error.code !== 'IMAGE_NOT_FOUND';
  };

  const fetchWorkspace = useCallback(async () => {
    const gen = ++generationRef.current;
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;

    const targetCaseId = caseId;
    activeImageIdRef.current = null;

    try {
      const currentRes = await authorizedRequest((accessToken) =>
        getCurrentXrayImage(accessToken, targetCaseId, { signal: controller.signal }),
      );
      if (
        !mountedRef.current ||
        generationRef.current !== gen ||
        activeCaseIdRef.current !== targetCaseId
      ) {
        return;
      }

      if (!currentRes.image) {
        setImage(null);
        setAnalysis(null);
        setLoading(false);
        return;
      }

      const loadedImage = currentRes.image;
      activeImageIdRef.current = loadedImage.imageId;
      setImage(loadedImage);
      setLoading(false);
      setAnalysisLoading(true);

      try {
        const analysisRes = await authorizedRequest((accessToken) =>
          getXrayAnalysis(accessToken, targetCaseId, loadedImage.imageId, {
            signal: controller.signal,
          }),
        );
        if (
          !mountedRef.current ||
          generationRef.current !== gen ||
          activeCaseIdRef.current !== targetCaseId ||
          activeImageIdRef.current !== loadedImage.imageId
        ) {
          return;
        }
        setAnalysis(analysisRes);
      } catch (analysisErr) {
        if (
          !mountedRef.current ||
          generationRef.current !== gen ||
          activeCaseIdRef.current !== targetCaseId ||
          activeImageIdRef.current !== loadedImage.imageId
        ) {
          return;
        }
        if (isCaseAccessError(analysisErr)) {
          onCaseLostAccess?.();
          return;
        }
        setActionError(formatXrayError(analysisErr));
      } finally {
        if (
          mountedRef.current &&
          generationRef.current === gen &&
          activeCaseIdRef.current === targetCaseId
        ) {
          setAnalysisLoading(false);
        }
      }
    } catch (err) {
      if (
        !mountedRef.current ||
        generationRef.current !== gen ||
        activeCaseIdRef.current !== targetCaseId
      ) {
        return;
      }
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      if (isCaseAccessError(err)) {
        onCaseLostAccess?.();
        return;
      }
      setLoadError(formatXrayError(err));
      setLoading(false);
    }
  }, [authorizedRequest, caseId, onCaseLostAccess]);

  const handleRetryLoad = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    setActionError(null);
    setSelectedLabel(null);
    setImage(null);
    setAnalysis(null);
    void fetchWorkspace();
  }, [fetchWorkspace]);

  useEffect(() => {
    if (authStatus !== 'authenticated') {
      return undefined;
    }
    analyzeInFlightRef.current = false;
    let active = true;
    void Promise.resolve().then(() => {
      if (active) {
        return fetchWorkspace();
      }
      return undefined;
    });
    return () => {
      active = false;
      abortControllerRef.current?.abort();
    };
  }, [authStatus, fetchWorkspace]);

  const handleUploadSuccess = useCallback(
    async (submitCaseId: string, response: XrayImageResponse) => {
      if (!mountedRef.current || activeCaseIdRef.current !== submitCaseId) {
        return;
      }
      const gen = ++generationRef.current;
      const newImage = response.image;
      activeImageIdRef.current = newImage.imageId;
      setDialogMode(null);
      setImage(newImage);
      setAnalysis(null);
      setSelectedLabel(null);
      setActionError(null);
      setAnalysisLoading(true);

      try {
        const analysisRes = await authorizedRequest((accessToken) =>
          getXrayAnalysis(accessToken, submitCaseId, newImage.imageId),
        );
        if (
          !mountedRef.current ||
          generationRef.current !== gen ||
          activeCaseIdRef.current !== submitCaseId ||
          activeImageIdRef.current !== newImage.imageId
        ) {
          return;
        }
        setAnalysis(analysisRes);
      } catch (err) {
        if (
          !mountedRef.current ||
          generationRef.current !== gen ||
          activeCaseIdRef.current !== submitCaseId ||
          activeImageIdRef.current !== newImage.imageId
        ) {
          return;
        }
        if (isCaseAccessError(err)) {
          onCaseLostAccess?.();
          return;
        }
        setActionError(formatXrayError(err));
      } finally {
        if (
          mountedRef.current &&
          generationRef.current === gen &&
          activeCaseIdRef.current === submitCaseId
        ) {
          setAnalysisLoading(false);
        }
      }
    },
    [authorizedRequest, onCaseLostAccess],
  );

  const handleRefreshAnalysis = useCallback(async () => {
    if (!image) {
      return;
    }
    const targetCaseId = caseId;
    const targetImageId = image.imageId;
    const gen = generationRef.current;
    setAnalysisLoading(true);
    setActionError(null);

    try {
      const analysisRes = await authorizedRequest((accessToken) =>
        getXrayAnalysis(accessToken, targetCaseId, targetImageId),
      );
      if (
        !mountedRef.current ||
        generationRef.current !== gen ||
        activeCaseIdRef.current !== targetCaseId ||
        activeImageIdRef.current !== targetImageId
      ) {
        return;
      }
      setAnalysis(analysisRes);
    } catch (err) {
      if (
        !mountedRef.current ||
        generationRef.current !== gen ||
        activeCaseIdRef.current !== targetCaseId ||
        activeImageIdRef.current !== targetImageId
      ) {
        return;
      }
      if (isCaseAccessError(err)) {
        onCaseLostAccess?.();
        return;
      }
      setActionError(formatXrayError(err));
    } finally {
      if (
        mountedRef.current &&
        generationRef.current === gen &&
        activeCaseIdRef.current === targetCaseId &&
        activeImageIdRef.current === targetImageId
      ) {
        setAnalysisLoading(false);
      }
    }
  }, [authorizedRequest, caseId, image, onCaseLostAccess]);

  const handleRunAnalysis = useCallback(
    async (intent: 'run' | 'retry' = 'run') => {
      if (!image || analyzeInFlightRef.current) {
        return;
      }
      const targetCaseId = caseId;
      const targetImageId = image.imageId;
      const gen = generationRef.current;
      analyzeInFlightRef.current = true;
      setProcessing(true);
      setActionError(null);

      try {
        const result = await authorizedRequest((accessToken) =>
          processXrayAnalysis(accessToken, targetCaseId, targetImageId, intent),
        );
        if (
          !mountedRef.current ||
          generationRef.current !== gen ||
          activeCaseIdRef.current !== targetCaseId ||
          activeImageIdRef.current !== targetImageId
        ) {
          return;
        }
        setAnalysis(result);
      } catch (err) {
        if (
          !mountedRef.current ||
          generationRef.current !== gen ||
          activeCaseIdRef.current !== targetCaseId ||
          activeImageIdRef.current !== targetImageId
        ) {
          return;
        }
        if (isCaseAccessError(err)) {
          onCaseLostAccess?.();
          return;
        }
        setActionError(formatXrayError(err));
      } finally {
        analyzeInFlightRef.current = false;
        if (
          mountedRef.current &&
          generationRef.current === gen &&
          activeCaseIdRef.current === targetCaseId &&
          activeImageIdRef.current === targetImageId
        ) {
          setProcessing(false);
        }
      }
    },
    [authorizedRequest, caseId, image, onCaseLostAccess],
  );

  const canReplaceImage = Boolean(image && analysis?.status === 'not_started' && !processing);
  const replaceLocked = Boolean(image && analysis && analysis.status !== 'not_started');

  if (loading) {
    return (
      <Card>
        <CardBody>
          <LoadingState message="Đang tải không gian ảnh X-quang..." />
        </CardBody>
      </Card>
    );
  }

  if (loadError) {
    return (
      <Card>
        <CardBody>
          <ErrorState message={loadError} onRetry={handleRetryLoad} />
        </CardBody>
      </Card>
    );
  }

  return (
    <div className="tm-stack" data-testid="xray-workspace">
      <Card>
        <CardBody>
          <div className="tm-xray-toolbar">
            <div className="tm-xray-toolbar__meta">
              <div
                style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}
              >
                <strong>Ảnh X-quang ngực thẳng (PA)</strong>
                {image ? (
                  <>
                    <Badge variant="success">PA đã xác nhận</Badge>
                    <Badge variant="neutral">
                      {image.width} × {image.height} px · PNG
                    </Badge>
                    <Badge variant="neutral">{formatBytes(image.sizeBytes)}</Badge>
                    {replaceLocked ? (
                      <Badge variant="warning" data-testid="xray-replace-locked-badge">
                        Đã khóa thay thế sau phân tích
                      </Badge>
                    ) : null}
                  </>
                ) : (
                  <Badge variant="neutral">Chưa có ảnh</Badge>
                )}
              </div>
              {image ? (
                <p
                  className="tm-text-muted"
                  style={{ fontSize: '0.8125rem', margin: '0.25rem 0 0' }}
                >
                  Tải lên lúc {new Date(image.uploadedAt).toLocaleString('vi-VN')}
                </p>
              ) : (
                <p
                  className="tm-text-muted"
                  style={{ fontSize: '0.8125rem', margin: '0.25rem 0 0' }}
                >
                  Mỗi ca lưu 1 ảnh X-quang hiện tại (PNG/JPEG, tối đa 10 MiB). Hệ thống chỉ phân
                  tích khi bác sĩ hoặc nhân viên nhấn nút chạy.
                </p>
              )}
            </div>

            <div className="tm-xray-toolbar__actions">
              {!image ? (
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setDialogMode('upload')}
                  data-testid="xray-open-upload-btn"
                >
                  Tải lên ảnh X-quang
                </Button>
              ) : (
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={!canReplaceImage}
                  title={
                    replaceLocked
                      ? 'Ảnh đã phân tích hoặc đang xử lý, không thể thay thế.'
                      : 'Thay thế ảnh X-quang hiện tại trước khi phân tích'
                  }
                  onClick={() => setDialogMode('replace')}
                  data-testid="xray-open-replace-btn"
                >
                  Thay thế ảnh
                </Button>
              )}
            </div>
          </div>
        </CardBody>
      </Card>

      {!image ? (
        <Card>
          <CardBody>
            <div className="tm-stack" style={{ alignItems: 'center' }}>
              <EmptyState message="Ca bệnh chưa có ảnh X-quang ngực. Nhấn “Tải lên ảnh X-quang” để thêm ảnh PNG hoặc JPEG." />
              <Button
                variant="primary"
                onClick={() => setDialogMode('upload')}
                data-testid="xray-empty-upload-btn"
              >
                Tải lên ảnh X-quang
              </Button>
            </div>
          </CardBody>
        </Card>
      ) : (
        <>
          {replaceLocked ? (
            <Alert variant="info">
              Ảnh X-quang đã được khóa thay thế vì quá trình phân tích đã bắt đầu hoặc hoàn tất.
            </Alert>
          ) : null}
          <div className="tm-xray-workspace">
            <XrayViewer
              key={`xray-viewer-${image.imageId}`}
              caseId={caseId}
              image={image}
              predictions={analysis?.status === 'succeeded' ? analysis.predictions : []}
              selectedLabel={selectedLabel}
              onSelectLabel={setSelectedLabel}
              onCaseLostAccess={onCaseLostAccess}
            />
            <PredictionPanel
              analysis={analysis}
              loading={analysisLoading}
              processing={processing}
              actionError={actionError}
              selectedLabel={selectedLabel}
              onSelectLabel={setSelectedLabel}
              onRun={() => void handleRunAnalysis('run')}
              onRetry={() => void handleRunAnalysis('retry')}
              onRefresh={() => void handleRefreshAnalysis()}
            />
          </div>
        </>
      )}

      {dialogMode !== null ? (
        <XrayUploadDialog
          key={`${dialogMode}-${caseId}-${image?.imageId ?? 'none'}`}
          open
          mode={dialogMode}
          caseId={caseId}
          currentImageId={image?.imageId ?? null}
          onClose={() => setDialogMode(null)}
          onSuccess={(submitCaseId, res) => {
            void handleUploadSuccess(submitCaseId, res);
          }}
          onCaseLostAccess={onCaseLostAccess}
        />
      ) : null}
    </div>
  );
}
