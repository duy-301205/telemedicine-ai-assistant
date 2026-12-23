import {
  ApiClientError,
  classifyApiError,
  DEFAULT_API_TIMEOUT_MS,
  type ActivityRequestOptions,
} from '../authentication/apiClient';
import type { ExportDownload, ExportFormat } from '../reports/api';

export type { ExportDownload, ExportFormat };

export type StatementOrigin = 'AI_GENERATED' | 'DOCTOR_AUTHORED';
export type ConsultationState = 'PREPARING' | 'IN_PROGRESS' | 'COMPLETED';
export type MeetingObservation = 'UNKNOWN' | 'WAITING' | 'RUNNING' | 'ENDED';

export interface DoctorEdit {
  statementId: string;
  replacement: string | null;
}

export interface DoctorContent {
  edits: DoctorEdit[];
  notes: string | null;
}

export interface EffectiveStatement {
  statementId: string;
  text: string;
  origin: StatementOrigin;
  evidenceIds: string[];
}

export interface SourceState {
  aiReportId: string;
  stale: boolean;
  isCurrent: boolean;
  generatorChanged: boolean;
  canConfirm: boolean;
}

export interface Draft {
  id: string;
  aiReportId: string;
  ownerId: string;
  revision: number;
  content: DoctorContent;
  savedAt: string;
}

export interface DraftWrite {
  expectedRevision: number;
  content: DoctorContent;
}

export interface ConfirmWrite {
  expectedDraftRevision: number;
  expectedCurrentConfirmedReportId: string | null;
  partialReviewed?: boolean;
}

export interface ConfirmedSummary {
  id: string;
  version: number;
  aiReportId: string;
  confirmedBy: string;
  confirmedAt: string;
  isCurrent: boolean;
  source: SourceState;
}

export interface ConfirmedDetail {
  doctorName?: string | null;
  summary: ConfirmedSummary;
  draftId: string;
  draftRevision: number;
  content: DoctorContent;
  statements: EffectiveStatement[];
  schemaVersion: number;
}

export interface DoctorWorkspace {
  selectedSource: SourceState | null;
  currentConfirmed: ConfirmedSummary | null;
  ownDraft: Draft | null;
  canEdit: boolean;
}

export interface ConfirmedHistory {
  items: ConfirmedSummary[];
  nextBeforeVersion: number | null;
}

export interface ConsultationSummary {
  id: string;
  sequence: number;
  state: ConsultationState;
  createdAt: string;
  startedAt: string | null;
  completedAt: string | null;
}

export interface MeetingReadiness {
  linked: boolean;
  observation: MeetingObservation;
  observedAt: string | null;
  meetingKey: string | null;
}

export interface Outcome {
  notes: string | null;
  result: string | null;
  savedBy: string;
  savedAt: string;
}

export interface ConsultationDoctor {
  summary: ConsultationSummary;
  hostDoctorId: string;
  confirmedReport: ConfirmedSummary;
  revision: number;
  meeting: MeetingReadiness;
  outcome: Outcome | null;
  canManage: boolean;
  canRequestJoin: boolean;
}

export interface ConsultationStaff {
  summary: ConsultationSummary;
}

export type ConsultationRead = ConsultationDoctor | ConsultationStaff;

export interface ConsultationHistory {
  items: ConsultationRead[];
  nextBeforeSequence: number | null;
}

export interface ConsultationCreate {
  confirmedReportId: string;
}

export interface PreparationWrite {
  expectedRevision: number;
  confirmedReportId: string;
  meetingKey?: string | null;
}

export interface RevisionWrite {
  expectedRevision: number;
}

export interface OutcomeWrite {
  expectedRevision: number;
  notes: string | null;
  result: string | null;
}

export interface CompleteWrite {
  expectedRevision: number;
  notes: string | null;
  result: string;
}

export interface JoinRequest {
  mode: 'EMBEDDED' | 'LINK';
}

export interface ZoomHostJoin {
  mode: 'EMBEDDED';
  meetingNumber: string;
  signature: string;
  passcode: string;
  displayName: string;
  expiresAt: string;
  actorRole: 'HOST';
  zak: string;
}

export interface ZoomParticipantJoin {
  mode: 'EMBEDDED';
  meetingNumber: string;
  signature: string;
  passcode: string;
  displayName: string;
  expiresAt: string;
  actorRole: 'PARTICIPANT';
}

export interface ZoomLinkJoin {
  mode: 'LINK';
  url: string;
}

export type ZoomJoinConfig = ZoomHostJoin | ZoomParticipantJoin | ZoomLinkJoin;

export interface ZoomHostAuthorizationStart {
  authorizationUrl: string;
  expiresAt: string;
}

export interface IdempotentRequestOptions extends ActivityRequestOptions {
  idempotencyKey?: string;
}

export function isConsultationDoctor(read: ConsultationRead): read is ConsultationDoctor {
  return 'hostDoctorId' in read && 'confirmedReport' in read;
}

export function isConsultationStaff(read: ConsultationRead): read is ConsultationStaff {
  return !isConsultationDoctor(read);
}

export function createIdempotencyKey(): string {
  if (typeof globalThis.crypto?.randomUUID === 'function') {
    return globalThis.crypto.randomUUID();
  }
  return '00000000-0000-4000-8000-000000000000';
}

async function parseErrorResponse(
  response: Response,
): Promise<{ code?: string; message?: string } | null> {
  try {
    const contentType = response.headers.get('Content-Type') ?? '';
    if (!contentType.includes('application/json')) {
      return null;
    }
    const parsed: unknown = await response.json();
    if (parsed && typeof parsed === 'object') {
      const record = parsed as Record<string, unknown>;
      return {
        code: typeof record.code === 'string' ? record.code : undefined,
        message: typeof record.message === 'string' ? record.message : undefined,
      };
    }
    return null;
  } catch {
    return null;
  }
}

async function performRequest(
  config: ActivityRequestOptions & {
    method: 'GET' | 'POST' | 'PUT';
    path: string;
    accessToken: string;
    accept?: string;
    csrf?: boolean;
    idempotencyKey?: string;
    contentType?: string;
    body?: BodyInit;
  },
): Promise<Response> {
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

  const headers = new Headers();
  headers.set('Authorization', `Bearer ${config.accessToken}`);
  if (config.accept) {
    headers.set('Accept', config.accept);
  }
  if (config.csrf) {
    headers.set('X-CSRF-Protection', '1');
  }
  if (config.idempotencyKey) {
    headers.set('Idempotency-Key', config.idempotencyKey);
  }
  if (config.contentType) {
    headers.set('Content-Type', config.contentType);
  }
  if (config.userActivity) {
    headers.set('X-User-Activity', '1');
  }

  try {
    const response = await fetch(config.path, {
      method: config.method,
      credentials: 'same-origin',
      headers,
      body: config.body,
      signal: controller.signal,
    });
    if (!response.ok) {
      const errorPayload = await parseErrorResponse(response);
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
    if (
      error !== null &&
      typeof error === 'object' &&
      'name' in error &&
      (error as { name?: unknown }).name === 'AbortError'
    ) {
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
    idempotencyKey?: string;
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
  confirmedReportId: string,
  format: ExportFormat,
): string {
  const fallback = `doctor-report-${confirmedReportId}.${format}`;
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

// 1. getDoctorReportWorkspace
export function getDoctorReportWorkspace(
  accessToken: string,
  caseId: string,
  options: ActivityRequestOptions & { aiReportId?: string } = {},
): Promise<DoctorWorkspace> {
  const { aiReportId, ...rest } = options;
  const basePath = `/api/medical-record/cases/${encodeURIComponent(caseId)}/doctor-reports`;
  const path = aiReportId ? `${basePath}?aiReportId=${encodeURIComponent(aiReportId)}` : basePath;
  return requestJson<DoctorWorkspace>({
    ...rest,
    method: 'GET',
    path,
    accessToken,
  });
}

// 2. saveDoctorReportDraft
export function saveDoctorReportDraft(
  accessToken: string,
  caseId: string,
  aiReportId: string,
  payload: DraftWrite,
  options: IdempotentRequestOptions = {},
): Promise<Draft> {
  const { idempotencyKey = createIdempotencyKey(), ...rest } = options;
  return requestJson<Draft>({
    ...rest,
    method: 'PUT',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/doctor-reports/ai/${encodeURIComponent(aiReportId)}/draft`,
    accessToken,
    csrf: true,
    idempotencyKey,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

// 3. confirmDoctorReport
export function confirmDoctorReport(
  accessToken: string,
  caseId: string,
  aiReportId: string,
  payload: ConfirmWrite,
  options: IdempotentRequestOptions = {},
): Promise<ConfirmedDetail> {
  const { idempotencyKey = createIdempotencyKey(), ...rest } = options;
  return requestJson<ConfirmedDetail>({
    ...rest,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/doctor-reports/ai/${encodeURIComponent(aiReportId)}/draft/confirm`,
    accessToken,
    csrf: true,
    idempotencyKey,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

// 4. listConfirmedDoctorReports
export function listConfirmedDoctorReports(
  accessToken: string,
  caseId: string,
  options: ActivityRequestOptions & { beforeVersion?: number; limit?: number } = {},
): Promise<ConfirmedHistory> {
  const { beforeVersion, limit, ...rest } = options;
  const params = new URLSearchParams();
  if (typeof beforeVersion === 'number') {
    params.set('beforeVersion', String(beforeVersion));
  }
  if (typeof limit === 'number') {
    params.set('limit', String(limit));
  }
  const qs = params.toString();
  const basePath = `/api/medical-record/cases/${encodeURIComponent(caseId)}/doctor-reports/confirmed`;
  return requestJson<ConfirmedHistory>({
    ...rest,
    method: 'GET',
    path: qs ? `${basePath}?${qs}` : basePath,
    accessToken,
  });
}

// 5. getConfirmedDoctorReport
export function getConfirmedDoctorReport(
  accessToken: string,
  caseId: string,
  confirmedReportId: string,
  options: ActivityRequestOptions = {},
): Promise<ConfirmedDetail> {
  return requestJson<ConfirmedDetail>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/doctor-reports/confirmed/${encodeURIComponent(confirmedReportId)}`,
    accessToken,
  });
}

// 6. exportConfirmedDoctorReport
export async function exportConfirmedDoctorReport(
  accessToken: string,
  caseId: string,
  confirmedReportId: string,
  format: ExportFormat,
  options: ActivityRequestOptions = {},
): Promise<ExportDownload> {
  const expectedMime = format === 'pdf' ? 'application/pdf' : 'application/json';
  const response = await performRequest({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/doctor-reports/confirmed/${encodeURIComponent(confirmedReportId)}/export/${format}`,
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
    confirmedReportId,
    format,
  );
  return { blob, filename, contentType };
}

// 7. listConsultations
export function listConsultations(
  accessToken: string,
  caseId: string,
  options: ActivityRequestOptions & { beforeSequence?: number; limit?: number } = {},
): Promise<ConsultationHistory> {
  const { beforeSequence, limit, ...rest } = options;
  const params = new URLSearchParams();
  if (typeof beforeSequence === 'number') {
    params.set('beforeSequence', String(beforeSequence));
  }
  if (typeof limit === 'number') {
    params.set('limit', String(limit));
  }
  const qs = params.toString();
  const basePath = `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations`;
  return requestJson<ConsultationHistory>({
    ...rest,
    method: 'GET',
    path: qs ? `${basePath}?${qs}` : basePath,
    accessToken,
  });
}

// 8. createConsultation
export function createConsultation(
  accessToken: string,
  caseId: string,
  payload: ConsultationCreate,
  options: IdempotentRequestOptions = {},
): Promise<ConsultationDoctor> {
  const { idempotencyKey = createIdempotencyKey(), ...rest } = options;
  return requestJson<ConsultationDoctor>({
    ...rest,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations`,
    accessToken,
    csrf: true,
    idempotencyKey,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

// 9. getConsultation
export function getConsultation(
  accessToken: string,
  caseId: string,
  consultationId: string,
  options: ActivityRequestOptions = {},
): Promise<ConsultationRead> {
  return requestJson<ConsultationRead>({
    ...options,
    method: 'GET',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations/${encodeURIComponent(consultationId)}`,
    accessToken,
  });
}

// 10. updateConsultationPreparation
export function updateConsultationPreparation(
  accessToken: string,
  caseId: string,
  consultationId: string,
  payload: PreparationWrite,
  options: IdempotentRequestOptions = {},
): Promise<ConsultationDoctor> {
  const { idempotencyKey = createIdempotencyKey(), ...rest } = options;
  return requestJson<ConsultationDoctor>({
    ...rest,
    method: 'PUT',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations/${encodeURIComponent(consultationId)}/preparation`,
    accessToken,
    csrf: true,
    idempotencyKey,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

// 11. startConsultation
export function startConsultation(
  accessToken: string,
  caseId: string,
  consultationId: string,
  payload: RevisionWrite,
  options: IdempotentRequestOptions = {},
): Promise<ConsultationDoctor> {
  const { idempotencyKey = createIdempotencyKey(), ...rest } = options;
  return requestJson<ConsultationDoctor>({
    ...rest,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations/${encodeURIComponent(consultationId)}/start`,
    accessToken,
    csrf: true,
    idempotencyKey,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

// 12. saveConsultationOutcome
export function saveConsultationOutcome(
  accessToken: string,
  caseId: string,
  consultationId: string,
  payload: OutcomeWrite,
  options: IdempotentRequestOptions = {},
): Promise<ConsultationDoctor> {
  const { idempotencyKey = createIdempotencyKey(), ...rest } = options;
  return requestJson<ConsultationDoctor>({
    ...rest,
    method: 'PUT',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations/${encodeURIComponent(consultationId)}/outcome`,
    accessToken,
    csrf: true,
    idempotencyKey,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

// 13. completeConsultation
export function completeConsultation(
  accessToken: string,
  caseId: string,
  consultationId: string,
  payload: CompleteWrite,
  options: IdempotentRequestOptions = {},
): Promise<ConsultationDoctor> {
  const { idempotencyKey = createIdempotencyKey(), ...rest } = options;
  return requestJson<ConsultationDoctor>({
    ...rest,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations/${encodeURIComponent(consultationId)}/complete`,
    accessToken,
    csrf: true,
    idempotencyKey,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

// 14. issueConsultationJoinConfig
export function issueConsultationJoinConfig(
  accessToken: string,
  caseId: string,
  consultationId: string,
  payload: JoinRequest,
  options: ActivityRequestOptions = {},
): Promise<ZoomJoinConfig> {
  return requestJson<ZoomJoinConfig>({
    ...options,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations/${encodeURIComponent(consultationId)}/join-config`,
    accessToken,
    csrf: true,
    contentType: 'application/json',
    body: JSON.stringify(payload),
  });
}

// 15. beginConsultationZoomAuthorization
export function beginConsultationZoomAuthorization(
  accessToken: string,
  caseId: string,
  consultationId: string,
  options: ActivityRequestOptions = {},
): Promise<ZoomHostAuthorizationStart> {
  return requestJson<ZoomHostAuthorizationStart>({
    ...options,
    method: 'POST',
    path: `/api/medical-record/cases/${encodeURIComponent(caseId)}/consultations/${encodeURIComponent(consultationId)}/zoom-authorization`,
    accessToken,
    csrf: true,
  });
}

// 16. completeConsultationZoomAuthorization (browser redirect endpoint URL helper)
export function completeConsultationZoomAuthorizationUrl(params: {
  state: string;
  code?: string;
  error?: string;
}): string {
  const search = new URLSearchParams({ state: params.state });
  if (params.code !== undefined) {
    search.set('code', params.code);
  }
  if (params.error !== undefined) {
    search.set('error', params.error);
  }
  return `/api/medical-record/consultations/zoom-oauth/callback?${search.toString()}`;
}

const CONSULTATION_ERROR_MESSAGES: Record<string, string> = {
  PARTIAL_REVIEW_REQUIRED:
    'Vui lòng đối chiếu hồ sơ gốc, lưu ghi chú và xác nhận đã xử lý phần thiếu.',
  DOCTOR_DRAFT_CHANGED:
    'Bản nháp đã thay đổi trên máy chủ từ phiên làm việc khác. Vui lòng tải lại dữ liệu mới nhất rồi đối chiếu trước khi lưu.',
  DOCTOR_CONFIRMED_CHANGED:
    'Bản xác nhận hiện hành đã được cập nhật bởi thao tác khác. Vui lòng tải lại workspace trước khi xác nhận.',
  DOCTOR_REPORT_STALE:
    'Nguồn dữ liệu hoặc phiên bản AI đã thay đổi. Vui lòng tạo lại báo cáo AI hiện hành trước khi xác nhận.',
  DOCTOR_REPORT_EXPORT_CHANGED:
    'Ngữ cảnh hoặc quyền xuất bản xác nhận đã thay đổi. Vui lòng tải lại phiên bản trước khi xuất.',
  CONFIRMED_EXPORT_CHANGED:
    'Ngữ cảnh hoặc quyền xuất bản xác nhận đã thay đổi. Vui lòng tải lại phiên bản trước khi xuất.',
  DOCTOR_REPORT_EXPORT_FAILED:
    'Không thể xuất tệp báo cáo đã xác nhận lúc này. Vui lòng thử lại sau.',
  CONSULTATION_ACTIVE_EXISTS:
    'Ca bệnh đã có một phiên hội chẩn đang chuẩn bị hoặc đang diễn ra. Mỗi ca chỉ có tối đa một phiên chưa hoàn tất.',
  CONSULTATION_STATE_CONFLICT:
    'Trạng thái phiên hội chẩn đã thay đổi hoặc không cho phép thao tác này. Vui lòng tải lại trạng thái phiên.',
  CONSULTATION_REVISION_CONFLICT:
    'Phiên hội chẩn đã được cập nhật ở nơi khác. Vui lòng tải lại dữ liệu mới nhất trước khi tiếp tục.',
  CONSULTATION_OUTCOME_REQUIRED:
    'Cần nhập kết quả hội chẩn hợp lệ trước khi hoàn tất phiên hội chẩn.',
  ZOOM_MEETING_NOT_CONFIGURED: 'Phòng họp Zoom chưa được cấu hình hoặc ánh xạ hợp lệ trên máy chủ.',
  ZOOM_MEETING_NOT_READY:
    'Phiên hội chẩn chưa gắn phòng họp Zoom hoặc bản báo cáo xác nhận chưa sẵn sàng.',
  ZOOM_HOST_AUTH_REQUIRED:
    'Cần ủy quyền lại tài khoản Zoom chủ trì (OAuth/ZAK đã hết hạn hoặc chưa cấp) để mở cuộc họp.',
  SERVICE_UNAVAILABLE:
    'Máy chủ tạm thời gián đoạn hoặc chưa xác nhận kết quả. Vui lòng tải lại trạng thái hiện hành trước khi thử lại.',
  ACCESS_DENIED: 'Bạn không có quyền thực hiện thao tác này trên hội chẩn của ca bệnh.',
  NOT_FOUND: 'Không tìm thấy ca bệnh, báo cáo xác nhận hoặc phiên hội chẩn được yêu cầu.',
  CSRF_REJECTED: 'Phiên bảo mật CSRF không hợp lệ. Vui lòng tải lại trang và thử lại.',
  PASSWORD_CHANGE_REQUIRED: 'Tài khoản cần đổi mật khẩu trước khi tiếp tục.',
};

export function formatConsultationError(error: unknown): string {
  if (error instanceof ApiClientError) {
    if (error.code && CONSULTATION_ERROR_MESSAGES[error.code]) {
      return CONSULTATION_ERROR_MESSAGES[error.code];
    }
    if (error.category === 'timeout') {
      return 'Yêu cầu quá thời gian chờ. Vui lòng tải lại trạng thái hiện hành trước khi thử lại (không tự tạo lại thao tác).';
    }
    if (error.category === 'network') {
      return 'Không thể kết nối tới máy chủ. Vui lòng kiểm tra mạng và tải lại trạng thái hiện hành.';
    }
    if (error.status === 403) {
      return CONSULTATION_ERROR_MESSAGES.ACCESS_DENIED;
    }
    if (error.status === 404) {
      return CONSULTATION_ERROR_MESSAGES.NOT_FOUND;
    }
    return error.message;
  }
  return 'Đã xảy ra lỗi không xác định khi xử lý hội chẩn.';
}
