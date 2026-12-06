import {
  ApiClientError,
  classifyApiError,
  DEFAULT_API_TIMEOUT_MS,
  type ActivityRequestOptions,
  type ApiClientRequestOptions,
} from '../authentication/apiClient';

export const MAX_XRAY_SOURCE_BYTES = 10 * 1024 * 1024;
export const MAX_XRAY_EDGE = 8192;
export const MAX_XRAY_PIXELS = 16_777_216;

export type XrayLabel = 'Cardiomegaly' | 'Pleural Effusion' | 'Lung Opacity';

export const XRAY_LABEL_META: readonly {
  label: XrayLabel;
  viLabel: string;
}[] = [
  { label: 'Cardiomegaly', viLabel: 'Tim to' },
  { label: 'Pleural Effusion', viLabel: 'Tràn dịch màng phổi' },
  { label: 'Lung Opacity', viLabel: 'Đám mờ phổi' },
];

export interface XrayImageMetadata {
  imageId: string;
  mediaType: 'image/png';
  sizeBytes: number;
  width: number;
  height: number;
  paConfirmed: true;
  uploadedAt: string;
  uploadedBy: string;
  sourceOrientation: number;
}

export interface CurrentXrayImageResponse {
  image: XrayImageMetadata | null;
}

export interface XrayImageResponse {
  image: XrayImageMetadata;
}

export interface XrayProviderInfo {
  kind: 'mock';
  id: string;
  version: string;
}

export interface XrayRoi {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface XrayPrediction {
  label: XrayLabel;
  score: number;
  rois: XrayRoi[];
}

export type XrayAnalysisErrorCode =
  'INVALID_FIXTURE' | 'PROCESSING_UNAVAILABLE' | 'PROCESSING_INTERRUPTED';

export type XrayAnalysisNotStarted = {
  imageId: string;
  status: 'not_started';
};

export type XrayAnalysisInProgress = {
  imageId: string;
  status: 'in_progress';
  provider: XrayProviderInfo;
};

export type XrayAnalysisSucceeded = {
  imageId: string;
  status: 'succeeded';
  provider: XrayProviderInfo;
  processedAt: string;
  predictions: XrayPrediction[];
};

export type XrayAnalysisNoFixture = {
  imageId: string;
  status: 'no_fixture';
  provider: XrayProviderInfo;
  processedAt: string;
};

export type XrayAnalysisFailed = {
  imageId: string;
  status: 'failed';
  provider: XrayProviderInfo;
  processedAt: string;
  error: {
    code: XrayAnalysisErrorCode;
    retryable: boolean;
  };
};

export type XrayAnalysis =
  | XrayAnalysisNotStarted
  | XrayAnalysisInProgress
  | XrayAnalysisSucceeded
  | XrayAnalysisNoFixture
  | XrayAnalysisFailed;

interface ErrorPayload {
  code: string;
  message: string;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isErrorPayload(value: unknown): value is ErrorPayload {
  return (
    isPlainObject(value) &&
    typeof value.code === 'string' &&
    value.code.length > 0 &&
    typeof value.message === 'string'
  );
}

async function performRequest(
  config: ApiClientRequestOptions & {
    method: 'GET' | 'POST' | 'PUT';
    path: string;
    accessToken: string;
    accept: string;
    csrf?: boolean;
    userActivity?: boolean;
    contentType?: string;
    extraHeaders?: Record<string, string>;
    body?: BodyInit;
  },
): Promise<Response> {
  const fetchFn = config.fetchFn ?? globalThis.fetch;
  const timeoutMs = config.timeoutMs ?? DEFAULT_API_TIMEOUT_MS;
  const controller = new AbortController();
  let didTimeout = false;

  const onExternalAbort = () => controller.abort();
  if (config.signal) {
    if (config.signal.aborted) {
      controller.abort();
    } else {
      config.signal.addEventListener('abort', onExternalAbort, { once: true });
    }
  }

  const timerId = globalThis.setTimeout(() => {
    didTimeout = true;
    controller.abort();
  }, timeoutMs);

  const headers: Record<string, string> = {
    Accept: config.accept,
    Authorization: `Bearer ${config.accessToken}`,
    ...config.extraHeaders,
  };
  if (config.csrf) {
    headers['X-CSRF-Protection'] = '1';
  }
  if (config.userActivity) {
    headers['X-User-Activity'] = '1';
  }
  if (config.contentType) {
    headers['Content-Type'] = config.contentType;
  }

  try {
    const response = await fetchFn(config.path, {
      method: config.method,
      headers,
      body: config.body,
      credentials: 'same-origin',
      signal: controller.signal,
    });
    if (!response.ok) {
      let errorPayload: ErrorPayload | undefined;
      try {
        const text = await response.text();
        const parsed = text ? (JSON.parse(text) as unknown) : undefined;
        if (isErrorPayload(parsed)) {
          errorPayload = parsed;
        }
      } catch {
        // Ignore malformed error body and fall back to status classification.
      }
      throw new ApiClientError({
        message: errorPayload?.message ?? `Yêu cầu thất bại (${response.status}).`,
        kind: 'http',
        category: classifyApiError(response.status, errorPayload?.code),
        status: response.status,
        code: errorPayload?.code,
      });
    }
    return response;
  } catch (error: unknown) {
    if (error instanceof ApiClientError) {
      throw error;
    }
    if (error instanceof Error && error.name === 'AbortError') {
      if (didTimeout) {
        throw new ApiClientError({
          message: 'Yêu cầu quá thời gian chờ.',
          kind: 'timeout',
          category: 'timeout',
        });
      }
      throw error;
    }
    throw new ApiClientError({
      message: 'Không thể kết nối tới máy chủ.',
      kind: 'network',
      category: 'network',
    });
  } finally {
    globalThis.clearTimeout(timerId);
    if (config.signal) {
      config.signal.removeEventListener('abort', onExternalAbort);
    }
  }
}

async function requestJson<T>(
  config: ActivityRequestOptions & {
    method: 'GET' | 'POST' | 'PUT';
    path: string;
    accessToken: string;
    csrf?: boolean;
    contentType?: string;
    extraHeaders?: Record<string, string>;
    body?: BodyInit;
  },
): Promise<T> {
  const response = await performRequest({
    ...config,
    accept: 'application/json',
  });
  try {
    const text = await response.text();
    return (text ? JSON.parse(text) : undefined) as T;
  } catch {
    throw new ApiClientError({
      message: 'Phản hồi từ máy chủ không hợp lệ.',
      kind: 'invalid_response',
      category: 'invalid_response',
      status: response.status,
    });
  }
}

export function getCurrentXrayImage(
  accessToken: string,
  caseId: string,
  options: ActivityRequestOptions = {},
): Promise<CurrentXrayImageResponse> {
  return requestJson<CurrentXrayImageResponse>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/xray`,
    accessToken,
    userActivity: options.userActivity ?? false,
  });
}

export function uploadXrayImage(
  accessToken: string,
  caseId: string,
  file: Blob,
  paConfirmed: boolean,
  options: ActivityRequestOptions = {},
): Promise<XrayImageResponse> {
  return requestJson<XrayImageResponse>({
    ...options,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/xray`,
    accessToken,
    csrf: true,
    userActivity: options.userActivity ?? true,
    contentType: 'application/octet-stream',
    extraHeaders: {
      'X-Xray-PA': paConfirmed ? 'true' : 'false',
    },
    body: file,
  });
}

export function replaceCurrentXrayImage(
  accessToken: string,
  caseId: string,
  imageId: string,
  file: Blob,
  paConfirmed: boolean,
  options: ActivityRequestOptions = {},
): Promise<XrayImageResponse> {
  return requestJson<XrayImageResponse>({
    ...options,
    method: 'PUT',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/xray/${encodeURIComponent(imageId)}`,
    accessToken,
    csrf: true,
    userActivity: options.userActivity ?? true,
    contentType: 'application/octet-stream',
    extraHeaders: {
      'X-Xray-PA': paConfirmed ? 'true' : 'false',
    },
    body: file,
  });
}

export async function readXrayImageContent(
  accessToken: string,
  caseId: string,
  imageId: string,
  options: ActivityRequestOptions = {},
): Promise<Blob> {
  const response = await performRequest({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/xray/${encodeURIComponent(imageId)}/content`,
    accessToken,
    accept: 'image/png',
    userActivity: options.userActivity ?? false,
  });
  const contentType = response.headers.get('content-type') ?? '';
  if (!contentType.toLowerCase().includes('image/png')) {
    throw new ApiClientError({
      message: 'Định dạng ảnh X-quang trả về không hợp lệ.',
      kind: 'invalid_response',
      category: 'invalid_response',
      status: response.status,
    });
  }
  return await response.blob();
}

export function getXrayAnalysis(
  accessToken: string,
  caseId: string,
  imageId: string,
  options: ActivityRequestOptions = {},
): Promise<XrayAnalysis> {
  return requestJson<XrayAnalysis>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/xray/${encodeURIComponent(imageId)}/analysis`,
    accessToken,
    userActivity: options.userActivity ?? false,
  });
}

export function processXrayAnalysis(
  accessToken: string,
  caseId: string,
  imageId: string,
  intent: 'run' | 'retry',
  options: ActivityRequestOptions = {},
): Promise<XrayAnalysis> {
  return requestJson<XrayAnalysis>({
    ...options,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/xray/${encodeURIComponent(imageId)}/analysis`,
    accessToken,
    csrf: true,
    userActivity: options.userActivity ?? true,
    contentType: 'application/json',
    body: JSON.stringify({ intent }),
  });
}

export function formatXrayError(error: unknown): string {
  if (error instanceof ApiClientError) {
    switch (error.code) {
      case 'NOT_FOUND':
        return 'Không tìm thấy ảnh X-quang hoặc bạn không có quyền truy cập.';
      case 'ACCESS_DENIED':
        return 'Bạn không có quyền thực hiện thao tác X-quang này.';
      case 'XRAY_PA_CONFIRMATION_REQUIRED':
        return 'Vui lòng xác nhận ảnh là X-quang ngực thẳng (PA) trước khi tải lên.';
      case 'XRAY_BODY_TOO_LARGE':
        return 'Dung lượng ảnh X-quang vượt quá giới hạn tối đa 10 MiB.';
      case 'UNSUPPORTED_MEDIA_TYPE':
      case 'UNSUPPORTED_XRAY_FORMAT':
        return 'Chỉ chấp nhận tệp ảnh PNG hoặc JPEG tĩnh hợp lệ (không hỗ trợ APNG/đa khung).';
      case 'INVALID_XRAY_IMAGE':
        return 'Tệp ảnh X-quang bị hỏng hoặc không đúng định dạng.';
      case 'XRAY_PIXEL_LIMIT':
        return 'Kích thước ảnh vượt quá giới hạn tối đa 8.192 px mỗi cạnh hoặc 16.777.216 pixel.';
      case 'XRAY_IMAGE_EXISTS':
        return 'Ca bệnh này đã có ảnh X-quang. Vui lòng dùng thao tác thay ảnh nếu được phép.';
      case 'XRAY_DUPLICATE':
        return 'Ảnh tải lên trùng với ảnh X-quang hiện có của ca.';
      case 'REPLACE_NOT_ALLOWED':
        return 'Không thể thay ảnh X-quang sau khi phân tích đã được bắt đầu.';
      case 'ANALYSIS_RETRY_REQUIRED':
        return 'Phân tích trước đó đã thất bại. Vui lòng dùng thao tác thử lại.';
      case 'ANALYSIS_RETRY_NOT_ALLOWED':
        return 'Không thể thử lại phân tích ở trạng thái hiện tại.';
      case 'STORAGE_UNAVAILABLE':
        return 'Kho lưu trữ ảnh X-quang tạm thời không khả dụng. Vui lòng thử lại.';
      default:
        break;
    }
    if (
      error.category === 'unavailable' ||
      error.category === 'network' ||
      error.category === 'timeout'
    ) {
      return 'Không thể kết nối hoặc dịch vụ tạm thời gián đoạn. Vui lòng thử lại.';
    }
    return error.message;
  }
  return 'Đã xảy ra lỗi không xác định.';
}
