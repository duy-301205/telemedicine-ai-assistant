import {
  ApiClientError,
  classifyApiError,
  DEFAULT_API_TIMEOUT_MS,
  type ActivityRequestOptions,
  type ApiClientRequestOptions,
} from '../authentication/apiClient';

export type SourceState =
  'missing' | 'not_processed' | 'in_progress' | 'no_fixture' | 'failed' | 'valid' | 'partial';

export type MedicalGroup =
  'symptoms' | 'medical_history' | 'medications' | 'allergies' | 'lab_test_times';

export type ReportGroup = MedicalGroup | 'xray';

export type GapReason =
  | 'missing'
  | 'not_processed'
  | 'in_progress'
  | 'no_fixture'
  | 'failed'
  | 'not_in_source'
  | 'unverified';

export type XrayLabel = 'Cardiomegaly' | 'Pleural Effusion' | 'Lung Opacity';

export type ExportFormat = 'pdf' | 'json';

export interface Generator {
  id: string;
  version: string;
}

export interface SourceReadiness {
  medicalRecord: SourceState;
  xray: SourceState;
  canGenerate: boolean;
  sourceToken: string;
  generator: Generator;
}

export interface SourceProvenance {
  kind: 'medical_record' | 'xray';
  state: SourceState;
  resourceId: string | null;
  attemptId: string | null;
  resultUpdatedAt: string | null;
  providerId: string | null;
  providerVersion: string | null;
}

export interface ReportSummary {
  id: string;
  version: number;
  createdAt: string;
  status: 'preliminary_mock';
  isCurrent: boolean;
  stale: boolean;
  generatorChanged: boolean;
  generator: Generator;
}

export interface Workspace {
  readiness: SourceReadiness;
  current: ReportSummary | null;
}

export interface History {
  items: ReportSummary[];
  nextBeforeVersion: number | null;
}

export interface GenerateRequest {
  sourceToken: string;
  expectedCurrentReportId: string | null;
}

export interface NormalizedBox {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export type CitationSourceType = 'native' | 'ocr';

export interface Citation {
  documentId: string;
  page: number;
  sourceType?: CitationSourceType;
  sourceText: string;
  rect: NormalizedBox;
}

export interface Roi {
  id: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface XrayEvidence {
  imageId: string;
  attemptId: string;
  label: XrayLabel;
  score: number;
  rois: Roi[];
}

export interface Evidence {
  id: string;
  kind: 'citation' | 'xray';
  citation: Citation | null;
  xray: XrayEvidence | null;
  availability: 'available' | 'unavailable';
}

export interface ReportStatement {
  id: string;
  group: ReportGroup;
  text: string;
  evidenceIds: string[];
}

export interface Gap {
  group: ReportGroup;
  reason: GapReason;
}

export interface ChecklistItem {
  id: string;
  text: string;
  reason: GapReason;
}

export interface ReportDocument {
  id: string;
  caseId: string;
  version: number;
  schemaVersion: number;
  createdAt: string;
  status: 'preliminary_mock';
  generator: Generator;
  warning: string;
  provenance: SourceProvenance[];
  statements: ReportStatement[];
  gaps: Gap[];
  checklist: ChecklistItem[];
  evidence: Evidence[];
}

export interface ClinicalRow {
  statementIds: string[];
  cells: Record<string, string>;
}

export interface ReportDetail {
  clinicalRows?: ClinicalRow[];
  report: ReportDocument;
  isCurrent: boolean;
  stale: boolean;
  generatorChanged: boolean;
}

export interface ExportDownload {
  blob: Blob;
  filename: string;
  contentType: string;
}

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
    method: 'GET' | 'POST';
    path: string;
    accessToken: string;
    accept: string;
    csrf?: boolean;
    userActivity?: boolean;
    contentType?: string;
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
    method: 'GET' | 'POST';
    path: string;
    accessToken: string;
    csrf?: boolean;
    contentType?: string;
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

function parseAttachmentFilename(
  headerValue: string | null,
  reportId: string,
  format: ExportFormat,
): string {
  const fallback = `report-${reportId}.${format}`;
  if (!headerValue) {
    return fallback;
  }
  const match = /filename="?([^";\r\n]+)"?/i.exec(headerValue);
  const raw = match?.[1]?.trim();
  if (!raw || raw.includes('/') || raw.includes('\\')) {
    return fallback;
  }
  return raw;
}

export function getReportWorkspace(
  accessToken: string,
  caseId: string,
  options: ActivityRequestOptions = {},
): Promise<Workspace> {
  return requestJson<Workspace>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/reports`,
    accessToken,
  });
}

export function generateReport(
  accessToken: string,
  caseId: string,
  payload: GenerateRequest,
  options: ActivityRequestOptions = {},
): Promise<ReportDetail> {
  return requestJson<ReportDetail>({
    ...options,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/reports`,
    accessToken,
    csrf: true,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

export function listReportHistory(
  accessToken: string,
  caseId: string,
  options: ActivityRequestOptions & { beforeVersion?: number; limit?: number } = {},
): Promise<History> {
  const params = new URLSearchParams();
  if (typeof options.beforeVersion === 'number') {
    params.set('beforeVersion', String(options.beforeVersion));
  }
  if (typeof options.limit === 'number') {
    params.set('limit', String(options.limit));
  }
  const qs = params.toString();
  const basePath = `/api/medical-record/cases/${encodeURIComponent(caseId)}/reports/history`;
  return requestJson<History>({
    ...options,
    method: 'GET',
    path: qs ? `${basePath}?${qs}` : basePath,
    accessToken,
  });
}

export function getReportVersion(
  accessToken: string,
  caseId: string,
  reportId: string,
  options: ActivityRequestOptions = {},
): Promise<ReportDetail> {
  return requestJson<ReportDetail>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/reports/${encodeURIComponent(reportId)}`,
    accessToken,
  });
}

export async function exportReportVersion(
  accessToken: string,
  caseId: string,
  reportId: string,
  format: ExportFormat,
  options: ActivityRequestOptions = {},
): Promise<ExportDownload> {
  const expectedMime = format === 'pdf' ? 'application/pdf' : 'application/json';
  const response = await performRequest({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/reports/${encodeURIComponent(reportId)}/export/${format}`,
    accessToken,
    accept: expectedMime,
  });
  const rawContentType = response.headers.get('Content-Type') ?? '';
  const contentType = rawContentType.split(';')[0]?.trim().toLowerCase() ?? '';
  if (contentType !== expectedMime) {
    throw new ApiClientError({
      message: 'Định dạng tệp xuất từ máy chủ không khớp yêu cầu.',
      kind: 'invalid_response',
      category: 'invalid_response',
      status: response.status,
    });
  }
  const blob = await response.blob();
  const filename = parseAttachmentFilename(
    response.headers.get('Content-Disposition'),
    reportId,
    format,
  );
  return { blob, filename, contentType };
}

const REPORT_ERROR_MESSAGES: Record<string, string> = {
  REPORT_SOURCE_CHANGED:
    'Nguồn dữ liệu đã thay đổi so với lần kiểm tra trước. Vui lòng tải lại trạng thái nguồn rồi thử lại.',
  REPORT_CURRENT_CHANGED:
    'Báo cáo hiện hành đã được cập nhật bởi thao tác khác. Vui lòng tải lại workspace trước khi tạo lại.',
  REPORT_NO_VALID_SOURCE:
    'Cần ít nhất một nguồn hợp lệ (hồ sơ PDF đã trích xuất hoặc ảnh X-quang đã phân tích) để tạo báo cáo.',
  REPORT_EXPORT_CHANGED:
    'Ngữ cảnh hoặc quyền xuất báo cáo đã thay đổi. Vui lòng tải lại phiên bản báo cáo trước khi xuất.',
  REPORT_UNAVAILABLE: 'Dữ liệu báo cáo tạm thời không khả dụng.',
  REPORT_EXPORT_FAILED: 'Không thể xuất tệp báo cáo lúc này. Vui lòng thử lại sau.',
  SERVICE_UNAVAILABLE:
    'Máy chủ tạm thời quá tải hoặc chưa xác nhận được kết quả. Vui lòng tải lại trạng thái hiện hành.',
  ACCESS_DENIED: 'Bạn không có quyền thực hiện thao tác này trên báo cáo của ca bệnh.',
  NOT_FOUND: 'Không tìm thấy ca bệnh hoặc phiên bản báo cáo được yêu cầu.',
  CSRF_REJECTED: 'Phiên bảo mật CSRF không hợp lệ. Vui lòng tải lại trang và thử lại.',
  PASSWORD_CHANGE_REQUIRED: 'Tài khoản cần đổi mật khẩu trước khi tiếp tục.',
};

export function formatReportError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code && REPORT_ERROR_MESSAGES[error.code]) {
      return REPORT_ERROR_MESSAGES[error.code];
    }
    if (error.category === 'timeout') {
      return 'Yêu cầu báo cáo quá thời gian chờ. Vui lòng tải lại trạng thái hiện hành trước khi thử lại.';
    }
    if (error.category === 'network') {
      return 'Không thể kết nối tới máy chủ. Vui lòng kiểm tra mạng và tải lại trạng thái.';
    }
    if (error.status === 403) {
      return REPORT_ERROR_MESSAGES.ACCESS_DENIED;
    }
    if (error.status === 404) {
      return REPORT_ERROR_MESSAGES.NOT_FOUND;
    }
    return error.message;
  }
  return 'Đã xảy ra lỗi không xác định khi xử lý báo cáo.';
}
