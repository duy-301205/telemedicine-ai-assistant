import { useEffect, useRef, useState } from 'react';
import { Alert, Badge, Button, Card, CardBody, CardHeader } from '../../components/ui';
import type { ZoomHostJoin, ZoomLinkJoin, ZoomParticipantJoin } from './api';

export interface ZoomEmbeddedClient {
  init: (options: Record<string, unknown>) => Promise<unknown>;
  join: (options: Record<string, unknown>) => Promise<unknown>;
  leaveMeeting?: () => Promise<unknown>;
  on?: (event: string, cb: (...args: unknown[]) => void) => void;
  off?: (event: string, cb: (...args: unknown[]) => void) => void;
}

export interface ZoomEmbeddedModule {
  createClient: () => ZoomEmbeddedClient;
  destroyClient?: () => void;
}

export type ZoomEmbeddedLoader = () => Promise<ZoomEmbeddedModule>;

const defaultZoomLoader: ZoomEmbeddedLoader = async () => {
  const mod = await import('@zoom/meetingsdk/embedded');
  return (mod.default ?? mod) as unknown as ZoomEmbeddedModule;
};

export interface ZoomMeetingPanelProps {
  caseId: string;
  consultationId: string;
  sessionId: string | null;
  active: boolean;
  busy?: boolean;
  canAuthorizeHost?: boolean;
  onStartHostOAuth?: () => void;
  embeddedConfig: ZoomHostJoin | ZoomParticipantJoin | null;
  linkConfig: ZoomLinkJoin | null;
  onRequestEmbedded: () => Promise<void>;
  onRequestFallbackLink: () => Promise<void>;
  onLeaveLocal?: () => void;
  loadZoomSdk?: ZoomEmbeddedLoader;
}

type SdkRuntimeStatus = 'idle' | 'loading' | 'joined' | 'error' | 'left';

function computeContainerSize(container: HTMLElement | null): { width: number; height: number } {
  const rawWidth = container?.clientWidth ?? 640;
  const width = Math.max(320, Math.min(rawWidth - 16, 1120));
  const height = Math.max(240, Math.min(Math.round(width * 0.45), 340));
  return { width, height };
}

export function ZoomMeetingPanel({
  caseId,
  consultationId,
  sessionId,
  active,
  busy = false,
  canAuthorizeHost = false,
  onStartHostOAuth,
  embeddedConfig,
  linkConfig,
  onRequestEmbedded,
  onRequestFallbackLink,
  onLeaveLocal,
  loadZoomSdk = defaultZoomLoader,
}: ZoomMeetingPanelProps) {
  const scopeKey = `${caseId}:${consultationId}:${sessionId ?? ''}`;
  const [sdkState, setSdkState] = useState<{
    scopeKey: string;
    status: SdkRuntimeStatus;
    error: string | null;
    viewportNarrow: boolean;
  }>({
    scopeKey,
    status: 'idle',
    error: null,
    viewportNarrow: typeof window !== 'undefined' ? window.innerWidth < 768 : false,
  });

  const containerRef = useRef<HTMLDivElement | null>(null);
  const sdkContainerRef = useRef<HTMLDivElement | null>(null);
  const clientRef = useRef<ZoomEmbeddedClient | null>(null);
  const sdkModuleRef = useRef<ZoomEmbeddedModule | null>(null);
  const activeScopeRef = useRef(scopeKey);
  const mountedRef = useRef(true);

  const currentSdkState =
    sdkState.scopeKey === scopeKey
      ? sdkState
      : {
          scopeKey,
          status: 'idle' as SdkRuntimeStatus,
          error: null,
          viewportNarrow: typeof window !== 'undefined' ? window.innerWidth < 768 : false,
        };

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    activeScopeRef.current = scopeKey;
  }, [scopeKey]);

  useEffect(() => {
    if (typeof window === 'undefined') {
      return undefined;
    }
    const checkViewport = () => {
      const narrow = window.innerWidth < 768;
      setSdkState((prev) =>
        prev.scopeKey === scopeKey && prev.viewportNarrow === narrow
          ? prev
          : { ...prev, scopeKey, viewportNarrow: narrow },
      );
    };
    window.addEventListener('resize', checkViewport);
    return () => window.removeEventListener('resize', checkViewport);
  }, [scopeKey]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || typeof ResizeObserver === 'undefined') {
      return undefined;
    }
    const observer = new ResizeObserver(() => {
      if (sdkContainerRef.current) {
        const { width, height } = computeContainerSize(containerRef.current);
        sdkContainerRef.current.style.maxWidth = `${width}px`;
        if (
          sdkContainerRef.current.style.minHeight &&
          sdkContainerRef.current.style.minHeight !== '0px'
        ) {
          sdkContainerRef.current.style.minHeight = `${height + 112}px`;
        }
      }
    });
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const cleanupSdk = () => {
      const currentClient = clientRef.current;
      const currentModule = sdkModuleRef.current;
      clientRef.current = null;
      sdkModuleRef.current = null;
      if (currentClient?.leaveMeeting) {
        void Promise.resolve(currentClient.leaveMeeting()).catch(() => {});
      }
      if (currentModule?.destroyClient) {
        try {
          currentModule.destroyClient();
        } catch {
          // Ignore SDK teardown errors when container is already unmounted.
        }
      }
    };

    if (!active || !embeddedConfig) {
      if (sdkContainerRef.current) {
        sdkContainerRef.current.style.minHeight = '0px';
      }
      cleanupSdk();
      return undefined;
    }

    let cancelled = false;
    const expectedScope = scopeKey;

    void (async () => {
      setSdkState((prev) => ({
        ...prev,
        scopeKey: expectedScope,
        status: 'loading',
        error: null,
      }));
      try {
        const sdkModule = await loadZoomSdk();
        if (cancelled || !mountedRef.current || activeScopeRef.current !== expectedScope) {
          // Importing the singleton does not create a client owned by this effect.
          return;
        }
        const rootElement = sdkContainerRef.current;
        if (!rootElement) {
          return;
        }
        const { width, height } = computeContainerSize(containerRef.current);
        rootElement.style.maxWidth = `${width}px`;
        rootElement.style.minHeight = `${height + 112}px`;

        const client = sdkModule.createClient();
        clientRef.current = client;
        sdkModuleRef.current = sdkModule;

        await client.init({
          zoomAppRoot: rootElement,
          language: 'vi-VN',
          patchJsMedia: true,
          leaveOnPageUnload: true,
          customize: {
            video: {
              isResizable: false,
              popper: {
                disableDraggable: true,
              },
              viewSizes: {
                default: {
                  width,
                  height,
                },
              },
            },
          },
        });
        if (cancelled || !mountedRef.current || activeScopeRef.current !== expectedScope) {
          if (clientRef.current === client) cleanupSdk();
          return;
        }

        const joinParams: Record<string, unknown> = {
          signature: embeddedConfig.signature,
          meetingNumber: embeddedConfig.meetingNumber,
          password: embeddedConfig.passcode,
          userName: embeddedConfig.displayName,
        };
        if (embeddedConfig.actorRole === 'HOST') {
          joinParams.zak = embeddedConfig.zak;
        }

        await client.join(joinParams);
        if (cancelled || !mountedRef.current || activeScopeRef.current !== expectedScope) {
          if (clientRef.current === client) cleanupSdk();
          return;
        }
        setSdkState((prev) => ({
          ...prev,
          scopeKey: expectedScope,
          status: 'joined',
          error: null,
        }));
      } catch {
        if (!cancelled && mountedRef.current && activeScopeRef.current === expectedScope) {
          cleanupSdk();
          setSdkState((prev) => ({
            ...prev,
            scopeKey: expectedScope,
            status: 'error',
            error:
              'Không thể khởi tạo Zoom Component View trên trình duyệt này. Vui lòng dùng Meeting Link dự phòng.',
          }));
        }
      }
    })();

    return () => {
      cancelled = true;
      cleanupSdk();
    };
  }, [active, embeddedConfig, loadZoomSdk, scopeKey]);

  function handleLeaveZoomOnly() {
    const currentClient = clientRef.current;
    const currentModule = sdkModuleRef.current;
    clientRef.current = null;
    sdkModuleRef.current = null;
    if (currentClient?.leaveMeeting) {
      void Promise.resolve(currentClient.leaveMeeting()).catch(() => {});
    }
    if (currentModule?.destroyClient) {
      try {
        currentModule.destroyClient();
      } catch {
        // Ignore teardown error.
      }
    }
    setSdkState((prev) => ({
      ...prev,
      scopeKey,
      status: 'left',
      error: null,
    }));
    onLeaveLocal?.();
  }

  return (
    <Card>
      <CardHeader
        title="Phòng họp Zoom nhúng (Component View)"
        subtitle="Trạng thái Zoom độc lập với trạng thái phiên hội chẩn."
        actions={
          <div className="tm-report-badges">
            <Badge
              variant={
                currentSdkState.status === 'joined'
                  ? 'success'
                  : currentSdkState.status === 'error'
                    ? 'danger'
                    : 'neutral'
              }
            >
              {currentSdkState.status === 'joined'
                ? 'SDK: Đang kết nối'
                : currentSdkState.status === 'loading'
                  ? 'SDK: Đang khởi tạo...'
                  : currentSdkState.status === 'error'
                    ? 'SDK: Lỗi nhúng'
                    : currentSdkState.status === 'left'
                      ? 'SDK: Đã rời cuộc họp'
                      : 'SDK: Chưa kết nối'}
            </Badge>
            {embeddedConfig && (
              <Badge variant={embeddedConfig.actorRole === 'HOST' ? 'primary' : 'info'}>
                {embeddedConfig.actorRole === 'HOST'
                  ? 'Vai trò Zoom: Chủ trì (Role 1)'
                  : 'Vai trò Zoom: Thành viên (Role 0)'}
              </Badge>
            )}
          </div>
        }
      />
      <CardBody>
        <div ref={containerRef} className="tm-zoom-panel">
          {currentSdkState.viewportNarrow && (
            <Alert variant="warning">
              Màn hình hẹp / thiết bị di động: Zoom Component View tối ưu cho desktop. Khuyến nghị
              sử dụng <strong>Meeting Link dự phòng</strong> để mở cuộc họp và quay lại ca bệnh sau
              khi hoàn tất.
            </Alert>
          )}

          {currentSdkState.error && <Alert variant="danger">{currentSdkState.error}</Alert>}

          <div className="tm-report-badges" style={{ flexWrap: 'wrap' }}>
            {!currentSdkState.viewportNarrow && (
              <Button
                type="button"
                variant="primary"
                disabled={!active || busy || currentSdkState.status === 'loading'}
                onClick={() => void onRequestEmbedded()}
              >
                {currentSdkState.status === 'joined'
                  ? 'Kết nối lại Zoom nhúng'
                  : 'Mở phòng họp Zoom trong trang'}
              </Button>
            )}
            <Button
              type="button"
              variant="secondary"
              disabled={!active || busy}
              onClick={() => void onRequestFallbackLink()}
            >
              Lấy Meeting Link dự phòng
            </Button>
            {canAuthorizeHost && onStartHostOAuth && (
              <Button
                type="button"
                variant="secondary"
                disabled={!active || busy}
                onClick={onStartHostOAuth}
              >
                Ủy quyền Zoom chủ trì (OAuth)
              </Button>
            )}
            {(currentSdkState.status === 'joined' || currentSdkState.status === 'loading') && (
              <Button type="button" variant="danger" onClick={handleLeaveZoomOnly}>
                Rời khung Zoom (giữ phiên hội chẩn)
              </Button>
            )}
          </div>

          {linkConfig && (
            <Alert variant="info">
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                <span>
                  <strong>Meeting Link dự phòng:</strong> Mở cuộc họp Zoom trong tab riêng và quay
                  lại tab này để ghi kết quả hội chẩn.
                </span>
                <div className="tm-report-badges">
                  <a
                    href={linkConfig.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="tm-btn tm-btn--secondary tm-btn--sm"
                  >
                    Mở Zoom Meeting Link
                  </a>
                  <span className="tm-mono tm-report-small">{linkConfig.url}</span>
                </div>
              </div>
            </Alert>
          )}

          <div
            ref={sdkContainerRef}
            data-testid="zoom-sdk-root"
            className="tm-zoom-sdk-stage"
            aria-label="Vùng hiển thị Zoom Meeting SDK Component View"
          />
        </div>
      </CardBody>
    </Card>
  );
}
