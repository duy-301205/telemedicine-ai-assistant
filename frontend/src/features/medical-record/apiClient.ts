import {
  ApiClientError,
  classifyApiError,
  DEFAULT_API_TIMEOUT_MS,
  type ActivityRequestOptions,
  type ApiClientRequestOptions,
} from '../authentication/apiClient';

export type ActiveConsultationState = 'PREPARING' | 'IN_PROGRESS' | null;

export interface CaseSummary {
  id: string;
  created_at: string;
  case_code?: string;
  has_document?: boolean;
  has_xray?: boolean;
  has_confirmed_report?: boolean;
  active_consultation_state?: ActiveConsultationState;
}

export interface DoctorCaseCounts {
  total_cases: number;
  active_consultation_cases: number;
  responsible_cases: number;
  pending_confirmation_cases: number;
  completed_consultation_cases: number;
}

export interface StaffCaseCounts {
  total_cases: number;
  active_consultation_cases: number;
  missing_document_cases: number;
  missing_xray_cases: number;
}

export type CaseDashboardSummary = DoctorCaseCounts | StaffCaseCounts;

export function isDoctorCaseCounts(summary: CaseDashboardSummary): summary is DoctorCaseCounts {
  return 'responsible_cases' in summary;
}

export function isStaffCaseCounts(summary: CaseDashboardSummary): summary is StaffCaseCounts {
  return 'missing_document_cases' in summary;
}

export interface CaseList {
  items: CaseSummary[];
  next_cursor: string | null;
}

export interface DocumentMetadata {
  id: string;
  case_id: string;
  original_filename: string;
  size_bytes: number;
  page_count: number;
  uploaded_at: string;
}

export interface CaseDetail extends CaseSummary {
  document: DocumentMetadata | null;
  can_manage_access: boolean;
}

export interface CaseMember {
  user_id: string;
  granted_at: string;
}

export interface CaseMembers {
  items: CaseMember[];
}

export interface AccountOption {
  id: string;
  display_name: string;
  role: 'DOCTOR' | 'STAFF';
}

export interface AccountOptionPage {
  items: AccountOption[];
  next_cursor: string | null;
}

export type CitationSourceType = 'native' | 'ocr';

export interface SourceRect {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export interface Citation {
  document_id: string;
  page: number;
  rect: SourceRect;
  source_text: string;
  source_type?: CitationSourceType;
}

export type ItemAssertion = 'present' | 'negated' | 'uncertain' | 'conflicting';

export type ExtractionWarningCode =
  | 'CHECK_ORDER_SOURCE'
  | 'CHECK_TIME_LINK'
  | 'CHECK_DOSE_LINK'
  | 'CHECK_ROW'
  | 'CHECK_CONFLICT'
  | 'ATTRIBUTE_UNSUPPORTED';

export type MedicationStatus =
  'home_current' | 'ordered' | 'administered' | 'stopped' | 'planned' | 'unknown';

export type TestTimeEvent = 'order' | 'collection' | 'result' | 'unknown';

export interface ItemMetadata {
  assertion: ItemAssertion;
  subject?: string;
  time?: string;
  warning_codes: (ExtractionWarningCode | string)[];
  status?: MedicationStatus;
  formulation?: string;
  dose?: string;
  frequency?: string;
  route?: string;
  event?: TestTimeEvent;
  test_name?: string;
  reaction?: string;
}

export interface ExtractedItem {
  value: string;
  citation: Citation;
  metadata?: ItemMetadata;
  additional_citations?: Citation[];
}

export type ExtractionGroupKey =
  'symptoms' | 'medical_history' | 'medications' | 'allergies' | 'test_times';

export type ExtractionGroupStatus = 'documented' | 'not_mentioned' | 'partial' | 'unverified';

export type ExtractionGroups = Record<ExtractionGroupKey, ExtractedItem[]>;

export type PageIssueQuality = 'degraded' | 'unreadable';

export type PageIssueReason =
  | 'RESOURCE_OR_VIEWPORT'
  | 'PAGE_DECODE'
  | 'OCR_DISABLED'
  | 'OCR_BUDGET'
  | 'OCR_FAILED'
  | 'TEXT_BUDGET'
  | 'MIXED'
  | 'LAYOUT';

export interface PageIssue {
  page: number;
  quality: PageIssueQuality;
  reason: PageIssueReason | string;
}

export interface ExtractionPartial {
  groups: ExtractionGroups;
  group_status: Record<ExtractionGroupKey, ExtractionGroupStatus>;
  page_issues?: PageIssue[];
  missing_pages?: boolean;
}

export type ExtractionSource = 'mock' | 'gemini';

export type ExtractionErrorCode =
  | 'EXTRACTION_UNAVAILABLE'
  | 'INVALID_EXTRACTION'
  | 'STORAGE_UNAVAILABLE'
  | 'EXTRACTION_NOT_ALLOWED'
  | 'EXTRACTION_BUSY'
  | 'EXTRACTION_STALE'
  | 'UNSUPPORTED_DOCUMENT'
  | 'EXTRACTION_TIMEOUT'
  | 'EXTRACTION_CONFIG'
  | 'EXTRACTION_QUOTA'
  | 'UNVERIFIED_SOURCE';

export interface ExtractionProvenance {
  provider: ExtractionSource | null;
  pipeline_key: string | null;
  model: string | null;
  prompt_version: string | null;
}

export interface ExtractionAttempt {
  source: ExtractionSource;
  status: 'succeeded' | 'no_fixture' | 'failed';
  error_code: string | null;
  pipeline_key: string | null;
  model: string | null;
  prompt_version: string | null;
  partial?: ExtractionPartial | null;
  attempted_at: string;
}

export function getCitationSourceType(citation: Citation): CitationSourceType {
  return citation.source_type === 'ocr' ? 'ocr' : 'native';
}

export function getItemCitations(item: ExtractedItem): Citation[] {
  if (!item.additional_citations || item.additional_citations.length === 0) {
    return [item.citation];
  }
  return [item.citation, ...item.additional_citations];
}

export function isValidSourceRect(rect: SourceRect | undefined | null): boolean {
  if (!rect) {
    return false;
  }
  const { left, top, right, bottom } = rect;
  return (
    Number.isFinite(left) &&
    Number.isFinite(top) &&
    Number.isFinite(right) &&
    Number.isFinite(bottom) &&
    left >= 0 &&
    top >= 0 &&
    right <= 1 &&
    bottom <= 1 &&
    left < right &&
    top < bottom
  );
}

export function isValidCitation(
  citation: Citation | undefined | null,
  expectedDocumentId?: string,
): boolean {
  if (!citation) {
    return false;
  }
  if (expectedDocumentId && citation.document_id !== expectedDocumentId) {
    return false;
  }
  if (!Number.isInteger(citation.page) || citation.page < 1) {
    return false;
  }
  if (typeof citation.source_text !== 'string' || citation.source_text.trim().length === 0) {
    return false;
  }
  return isValidSourceRect(citation.rect);
}

export interface ExtractionMetadataFields {
  configured_source?: ExtractionSource;
  configuration_changed?: boolean;
  stale?: boolean;
  provenance?: ExtractionProvenance | null;
  last_attempt?: ExtractionAttempt | null;
}

export type ExtractionNotStarted = ExtractionMetadataFields & {
  document_id: string;
  source: ExtractionSource;
  status: 'not_started';
};

export type ExtractionSuccess = ExtractionMetadataFields & {
  document_id: string;
  source: ExtractionSource;
  status: 'succeeded';
  groups: ExtractionGroups;
};

export type ExtractionNoFixture = ExtractionMetadataFields & {
  document_id: string;
  source: 'mock';
  status: 'no_fixture';
  groups: ExtractionGroups;
};

export type ExtractionFailed = ExtractionMetadataFields & {
  document_id: string;
  source: ExtractionSource;
  status: 'failed' | 'partial';
  error: {
    code: ExtractionErrorCode | string;
    retryable: boolean;
  };
};

export type ExtractionState =
  ExtractionNotStarted | ExtractionSuccess | ExtractionNoFixture | ExtractionFailed;

export type ProcessExtractionResponse =
  ExtractionSuccess | ExtractionNoFixture | (ExtractionFailed & { status: 'partial' });

export const MAX_PDF_BYTES = 10 * 1024 * 1024;
export const EXTRACTION_GROUP_ORDER: readonly { key: ExtractionGroupKey; label: string }[] = [
  { key: 'symptoms', label: 'Triệu chứng' },
  { key: 'medical_history', label: 'Tiền sử' },
  { key: 'medications', label: 'Thuốc' },
  { key: 'allergies', label: 'Dị ứng' },
  { key: 'test_times', label: 'Thời điểm xét nghiệm' },
];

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
    method: 'GET' | 'POST' | 'PUT' | 'DELETE';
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
    method: 'GET' | 'POST' | 'PUT' | 'DELETE';
    path: string;
    accessToken: string;
    csrf?: boolean;
    body?: unknown;
    expectNoContent?: boolean;
  },
): Promise<T> {
  const response = await performRequest({
    ...config,
    accept: 'application/json',
    contentType: config.body !== undefined ? 'application/json' : undefined,
    body: config.body !== undefined ? JSON.stringify(config.body) : undefined,
  });

  if (config.expectNoContent || response.status === 204) {
    return undefined as T;
  }

  let parsed: unknown;
  try {
    const text = await response.text();
    parsed = text ? (JSON.parse(text) as unknown) : undefined;
  } catch {
    throw new ApiClientError({
      message: 'Phản hồi từ máy chủ không hợp lệ.',
      kind: 'invalid_response',
      category: 'invalid_response',
      status: response.status,
    });
  }
  return parsed as T;
}

function buildCursorQuery(params?: {
  limit?: number;
  cursor?: string | null;
  caseCode?: string;
}): string {
  const search = new URLSearchParams();
  if (params?.limit !== undefined) {
    search.set('limit', String(params.limit));
  }
  if (params?.cursor) {
    search.set('cursor', params.cursor);
  }
  if (params?.caseCode) {
    search.set('case_code', params.caseCode);
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : '';
}

export function listCases(
  accessToken: string,
  params?: { limit?: number; cursor?: string | null; caseCode?: string },
  options: ActivityRequestOptions = {},
): Promise<CaseList> {
  return requestJson<CaseList>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases${buildCursorQuery(params)}`,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function getCaseSummary(
  accessToken: string,
  options: ActivityRequestOptions = {},
): Promise<CaseDashboardSummary> {
  return requestJson<CaseDashboardSummary>({
    ...options,
    method: 'GET',
    path: '/api/medical-record/cases/summary',
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function createCase(
  accessToken: string,
  responsibleDoctorId: string | null,
  options: ActivityRequestOptions = {},
): Promise<CaseSummary> {
  return requestJson<CaseSummary>({
    ...options,
    method: 'POST',
    path: '/api/medical-record/cases',
    accessToken,
    csrf: true,
    userActivity: options.userActivity ?? true,
    body: { responsible_doctor_id: responsibleDoctorId },
  });
}

export function getCase(
  accessToken: string,
  caseId: string,
  options: ActivityRequestOptions = {},
): Promise<CaseDetail> {
  return requestJson<CaseDetail>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}`,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function listCaseAssignees(
  accessToken: string,
  params?: { limit?: number; cursor?: string | null },
  options: ActivityRequestOptions = {},
): Promise<AccountOptionPage> {
  return requestJson<AccountOptionPage>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/assignees${buildCursorQuery(params)}`,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function listCaseMemberCandidates(
  accessToken: string,
  caseId: string,
  params?: { limit?: number; cursor?: string | null },
  options: ActivityRequestOptions = {},
): Promise<AccountOptionPage> {
  return requestJson<AccountOptionPage>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/member-candidates${buildCursorQuery(params)}`,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function listCaseMembers(
  accessToken: string,
  caseId: string,
  options: ActivityRequestOptions = {},
): Promise<CaseMembers> {
  return requestJson<CaseMembers>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/members`,
    accessToken,
    userActivity: options.userActivity ?? true,
  });
}

export function grantCaseAccess(
  accessToken: string,
  caseId: string,
  userId: string,
  options: ActivityRequestOptions = {},
): Promise<void> {
  return requestJson<void>({
    ...options,
    method: 'PUT',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/members/${encodeURIComponent(userId)}`,
    accessToken,
    csrf: true,
    userActivity: options.userActivity ?? true,
    expectNoContent: true,
  });
}

export function revokeCaseAccess(
  accessToken: string,
  caseId: string,
  userId: string,
  options: ActivityRequestOptions = {},
): Promise<void> {
  return requestJson<void>({
    ...options,
    method: 'DELETE',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/members/${encodeURIComponent(userId)}`,
    accessToken,
    csrf: true,
    userActivity: options.userActivity ?? true,
    expectNoContent: true,
  });
}

export async function uploadDocument(
  accessToken: string,
  caseId: string,
  file: Blob,
  originalFilename: string,
  options: ActivityRequestOptions = {},
): Promise<DocumentMetadata> {
  const response = await performRequest({
    ...options,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/documents`,
    accessToken,
    accept: 'application/json',
    contentType: 'application/pdf',
    csrf: true,
    userActivity: options.userActivity ?? true,
    extraHeaders: {
      'X-Original-Filename': encodeURIComponent(originalFilename),
    },
    body: file,
  });
  return (await response.json()) as DocumentMetadata;
}

export async function readDocumentContent(
  accessToken: string,
  caseId: string,
  documentId: string,
  options: ActivityRequestOptions = {},
): Promise<Uint8Array> {
  const response = await performRequest({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}/content`,
    accessToken,
    accept: 'application/pdf',
    userActivity: options.userActivity ?? false,
  });
  const contentType = response.headers.get('content-type') ?? '';
  if (!contentType.toLowerCase().includes('application/pdf')) {
    throw new ApiClientError({
      message: 'Định dạng tài liệu trả về không hợp lệ.',
      kind: 'invalid_response',
      category: 'invalid_response',
      status: response.status,
    });
  }
  const buffer = await response.arrayBuffer();
  return new Uint8Array(buffer);
}

export function getExtraction(
  accessToken: string,
  caseId: string,
  documentId: string,
  options: ActivityRequestOptions = {},
): Promise<ExtractionState> {
  return requestJson<ExtractionState>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}/extraction`,
    accessToken,
    userActivity: options.userActivity ?? false,
  });
}

export function processExtraction(
  accessToken: string,
  caseId: string,
  documentId: string,
  options: ActivityRequestOptions = {},
): Promise<ProcessExtractionResponse> {
  return requestJson<ProcessExtractionResponse>({
    timeoutMs: 65_000,
    ...options,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}/extraction`,
    accessToken,
    csrf: true,
    userActivity: options.userActivity ?? false,
  });
}

export function formatMedicalRecordError(error: unknown): string {
  if (error instanceof ApiClientError) {
    switch (error.code) {
      case 'NOT_FOUND':
        return 'Không tìm thấy ca hoặc bạn không có quyền truy cập.';
      case 'ACCESS_DENIED':
        return 'Bạn không có quyền thực hiện thao tác này.';
      case 'CASE_TARGET_INELIGIBLE':
        return 'Tài khoản được chọn không còn đủ điều kiện cho thao tác này.';
      case 'DOCUMENT_ALREADY_EXISTS':
        return 'Ca bệnh này đã có hồ sơ PDF. Hệ thống chỉ lưu một PDF cho mỗi ca.';
      case 'PDF_TOO_LARGE':
        return 'Dung lượng PDF vượt quá giới hạn tối đa 10 MiB.';
      case 'UNSUPPORTED_MEDIA_TYPE':
        return 'Chỉ chấp nhận tệp PDF đúng định dạng application/pdf.';
      case 'INVALID_FILENAME':
        return 'Tên tệp không hợp lệ.';
      case 'INVALID_PDF':
        return 'Tệp PDF bị hỏng hoặc không đúng định dạng.';
      case 'ENCRYPTED_PDF':
        return 'Không chấp nhận tệp PDF có mật khẩu bảo vệ.';
      case 'INVALID_PAGE_COUNT':
        return 'Hồ sơ PDF phải có ít nhất 1 trang.';
      case 'STORAGE_UNAVAILABLE':
        return 'Kho lưu trữ tài liệu tạm thời không khả dụng. Vui lòng thử lại.';
      case 'EXTRACTION_UNAVAILABLE':
        return 'Dịch vụ trích xuất AI tạm thời gián đoạn. Vui lòng thử lại.';
      case 'INVALID_EXTRACTION':
        return 'Kết quả trích xuất không hợp lệ hoặc sai nguồn trích dẫn.';
      case 'EXTRACTION_NOT_ALLOWED':
        return 'Tài liệu PDF này chưa nằm trong danh sách hồ sơ tổng hợp được phép gửi sang Gemini AI.';
      case 'EXTRACTION_BUSY':
        return 'Hệ thống đang xử lý một yêu cầu trích xuất AI khác. Vui lòng chờ giây lát rồi thử lại.';
      case 'EXTRACTION_STALE':
        return 'Dữ liệu hồ sơ hoặc cấu hình trích xuất đã thay đổi trong lúc xử lý. Vui lòng tải lại và thử lại.';
      case 'UNSUPPORTED_DOCUMENT':
        return 'Không thể phân tích đầy đủ PDF do bố cục, nội dung khó đọc hoặc giới hạn xử lý. Vui lòng xem lại tài liệu gốc.';
      case 'EXTRACTION_TIMEOUT':
        return 'Yêu cầu trích xuất AI quá thời gian chờ. Kết quả hợp lệ trước đó (nếu có) vẫn được giữ nguyên.';
      case 'EXTRACTION_CONFIG':
        return 'Cấu hình dịch vụ trích xuất AI chưa hợp lệ hoặc chưa sẵn sàng.';
      case 'EXTRACTION_QUOTA':
        return 'Dịch vụ trích xuất AI tạm thời vượt hạn mức sử dụng. Vui lòng thử lại sau.';
      case 'UNVERIFIED_SOURCE':
        return 'Kết quả trích xuất không thể đối chiếu nguồn trích dẫn hợp lệ trên tài liệu PDF.';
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
