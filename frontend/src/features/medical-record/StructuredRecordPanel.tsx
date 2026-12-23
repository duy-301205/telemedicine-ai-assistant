import type { ViewerCitation } from './PdfViewer';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorState,
  LoadingState,
  type BadgeVariant,
} from '../../components/ui';
import { ApiClientError } from '../authentication/apiClient';
import { useAuth } from '../authentication/useAuth';
import {
  EXTRACTION_GROUP_ORDER,
  formatMedicalRecordError,
  getCitationSourceType,
  getExtraction,
  getItemCitations,
  isValidCitation,
  processExtraction,
  type Citation,
  type ExtractedItem,
  type ExtractionGroupKey,
  type ExtractionGroupStatus,
  type ExtractionGroups,
  type ExtractionState,
  type ItemAssertion,
  type MedicationStatus,
  type PageIssue,
  type TestTimeEvent,
} from './apiClient';

interface StructuredRecordPanelProps {
  caseId: string;
  documentId: string;
  activeCitation: Citation | null;
  onSelectCitation: (citation: Citation | null) => void;
  onJumpToPage?: (page: number) => void;
  onCaseLostAccess?: () => void;
}

const EMPTY_GROUPS: ExtractionGroups = {
  symptoms: [],
  medical_history: [],
  medications: [],
  allergies: [],
  test_times: [],
};

const NON_RETRYABLE_ATTEMPT_ERRORS = new Set([
  'INVALID_EXTRACTION',
  'EXTRACTION_CONFIG',
  'EXTRACTION_QUOTA',
  'UNSUPPORTED_DOCUMENT',
  'UNVERIFIED_SOURCE',
  'EXTRACTION_NOT_ALLOWED',
]);

const GROUP_STATUS_META: Record<ExtractionGroupStatus, { label: string; variant: BadgeVariant }> = {
  documented: { label: 'Đã ghi nhận', variant: 'success' },
  partial: { label: 'Kết quả một phần', variant: 'warning' },
  not_mentioned: { label: 'Chưa có dữ liệu', variant: 'neutral' },
  unverified: { label: 'Chưa xác định được', variant: 'warning' },
};

const ASSERTION_META: Record<ItemAssertion, { label: string; variant: BadgeVariant }> = {
  present: { label: 'Có ghi nhận', variant: 'success' },
  negated: { label: 'Phủ định', variant: 'neutral' },
  uncertain: { label: 'Chưa chắc chắn', variant: 'warning' },
  conflicting: { label: 'Thông tin mâu thuẫn', variant: 'danger' },
};

const ASSERTION_GROUP_ORDER: readonly ItemAssertion[] = [
  'present',
  'negated',
  'uncertain',
  'conflicting',
];

const MEDICATION_STATUS_META: Record<MedicationStatus, { label: string; variant: BadgeVariant }> = {
  home_current: { label: 'Đang dùng', variant: 'success' },
  ordered: { label: 'Đã có y lệnh', variant: 'info' },
  administered: { label: 'Đã thực hiện', variant: 'success' },
  stopped: { label: 'Đã ngừng', variant: 'neutral' },
  planned: { label: 'Dự kiến sử dụng', variant: 'info' },
  unknown: { label: 'Chưa rõ trạng thái', variant: 'warning' },
};

const TEST_EVENT_LABELS: Record<TestTimeEvent, string> = {
  order: 'Chỉ định',
  collection: 'Lấy mẫu',
  result: 'Trả kết quả',
  unknown: 'Chưa rõ loại mốc',
};

const WARNING_CODE_LABELS: Record<string, string> = {
  CHECK_ORDER_SOURCE: 'Cần kiểm tra nguồn y lệnh',
  CHECK_TIME_LINK: 'Cần kiểm tra liên kết thời gian',
  CHECK_DOSE_LINK: 'Cần kiểm tra liên kết liều dùng',
  CHECK_ROW: 'Cần kiểm tra liên kết dòng/cột',
  CHECK_CONFLICT: 'Thông tin có mâu thuẫn, cần đối chiếu',
  ATTRIBUTE_UNSUPPORTED: 'Một số thuộc tính chưa đủ bằng chứng từ nguồn',
};

const PAGE_ISSUE_REASON_LABELS: Record<string, string> = {
  RESOURCE_OR_VIEWPORT: 'Giới hạn tài nguyên hoặc khung trang',
  PAGE_DECODE: 'Lỗi giải mã trang PDF',
  OCR_DISABLED: 'OCR đang tắt cho trang ảnh',
  OCR_BUDGET: 'Vượt ngân sách xử lý OCR',
  OCR_FAILED: 'OCR không đọc được trang',
  TEXT_BUDGET: 'Vượt giới hạn ký tự tài liệu',
  MIXED: 'Trang hỗn hợp chữ và ảnh',
  LAYOUT: 'Bố cục trang phức tạp hoặc khó đọc',
};

function formatWarningCode(code: string): string {
  return WARNING_CODE_LABELS[code] ?? `Cần đối chiếu (${code})`;
}

function formatPageIssueReason(reason: string): string {
  return PAGE_ISSUE_REASON_LABELS[reason] ?? reason;
}

function isSameCitation(a: Citation | null, b: Citation): boolean {
  if (!a) {
    return false;
  }
  return (
    a.document_id === b.document_id &&
    a.page === b.page &&
    a.source_text === b.source_text &&
    a.rect.left === b.rect.left &&
    a.rect.top === b.rect.top &&
    a.rect.right === b.rect.right &&
    a.rect.bottom === b.rect.bottom
  );
}

function formatFailedCode(code: string, source: 'mock' | 'gemini' = 'mock'): string {
  const providerLabel = source === 'gemini' ? 'Gemini AI' : 'Mock AI';
  switch (code) {
    case 'EXTRACTION_UNAVAILABLE':
      return `Dịch vụ trích xuất ${providerLabel} tạm thời gián đoạn. Vui lòng thử xử lý lại.`;
    case 'STORAGE_UNAVAILABLE':
      return 'Kho lưu trữ PDF tạm thời không đọc được để trích xuất. Vui lòng thử lại.';
    case 'INVALID_EXTRACTION':
      return 'Kết quả trích xuất không hợp lệ hoặc sai nguồn trích dẫn. Không công bố kết quả này.';
    case 'EXTRACTION_NOT_ALLOWED':
      return 'Tài liệu PDF này chưa nằm trong danh sách hồ sơ tổng hợp được phép gửi sang Gemini AI.';
    case 'EXTRACTION_BUSY':
      return 'Hệ thống đang xử lý một yêu cầu trích xuất AI khác. Vui lòng chờ giây lát rồi thử lại.';
    case 'EXTRACTION_STALE':
      return 'Dữ liệu hồ sơ hoặc cấu hình trích xuất đã thay đổi trong lúc xử lý. Vui lòng thử lại.';
    case 'UNSUPPORTED_DOCUMENT':
      return 'Không thể phân tích đầy đủ PDF do bố cục, nội dung khó đọc hoặc giới hạn xử lý. Vui lòng xem lại tài liệu gốc.';
    case 'EXTRACTION_TIMEOUT':
      return 'Yêu cầu trích xuất AI quá thời gian chờ. Vui lòng thử lại.';
    case 'EXTRACTION_CONFIG':
      return 'Cấu hình dịch vụ trích xuất AI chưa hợp lệ hoặc chưa sẵn sàng.';
    case 'EXTRACTION_QUOTA':
      return 'Dịch vụ trích xuất AI tạm thời vượt hạn mức sử dụng. Vui lòng thử lại sau.';
    case 'UNVERIFIED_SOURCE':
      return 'Kết quả trích xuất không thể đối chiếu nguồn trích dẫn hợp lệ trên tài liệu PDF.';
    default:
      return `Không thể xử lý trích xuất ${providerLabel}.`;
  }
}

function getProviderLabel(source: 'mock' | 'gemini', model?: string | null): string {
  if (source === 'gemini') {
    return model ? `Gemini AI · ${model}` : 'Gemini AI';
  }
  return 'Mock AI';
}

interface CitationControlProps {
  item: ExtractedItem;
  itemKey: string;
  documentId: string;
  activeCitation: Citation | null;
  onSelectCitation: (citation: Citation | null) => void;
}

function CitationControl({
  item,
  itemKey,
  documentId,
  activeCitation,
  onSelectCitation,
}: CitationControlProps) {
  const [expanded, setExpanded] = useState(false);
  const citations = getItemCitations(item);
  const matchedIdx = citations.findIndex((cit) => isSameCitation(activeCitation, cit));
  const matchedCitation = matchedIdx >= 0 ? citations[matchedIdx] : null;
  const displayCitation = matchedCitation ?? citations[0];
  const hasMultipleCitations = citations.length > 1;
  const hasInvalidCitation = citations.some((cit) => !isValidCitation(cit, documentId));

  return (
    <div className="tm-citation-block">
      <span className="tm-text-muted tm-citation-quote">
        Nguồn: “{displayCitation.source_text}”
        {getCitationSourceType(displayCitation) === 'ocr' && (
          <span
            className="tm-citation-source-tag"
            title="Trích xuất qua OCR từ ảnh scan, cần đối chiếu trực tiếp trên tài liệu gốc"
          >
            {' '}
            (OCR)
          </span>
        )}
      </span>

      <div className="tm-citation-actions">
        {!hasMultipleCitations ? (
          (() => {
            const cit = citations[0];
            const citActive = isSameCitation(activeCitation, cit);
            const valid = isValidCitation(cit, documentId);
            const isOcr = getCitationSourceType(cit) === 'ocr';
            return (
              <Button
                type="button"
                size="sm"
                variant={citActive ? 'primary' : 'secondary'}
                className="tm-citation-btn"
                aria-pressed={citActive}
                disabled={!valid}
                title={
                  !valid
                    ? 'Tọa độ nguồn trích dẫn không hợp lệ'
                    : isOcr
                      ? 'Nguồn OCR — bấm để đối chiếu trên tài liệu gốc'
                      : 'Nguồn văn bản PDF — bấm để xem vị trí trên tài liệu'
                }
                onClick={() => onSelectCitation(cit)}
              >
                {`Trang ${cit.page} — Xem nguồn${isOcr ? ' (OCR)' : ''}`}
              </Button>
            );
          })()
        ) : (
          <div className="tm-citation-multi">
            <Button
              type="button"
              size="sm"
              variant={matchedCitation ? 'primary' : 'secondary'}
              className="tm-citation-btn"
              aria-expanded={expanded}
              onClick={() => setExpanded((prev) => !prev)}
            >
              {`Xem nguồn (${citations.length})`}
            </Button>
            {matchedCitation && (
              <span className="tm-text-muted" style={{ fontSize: 'var(--text-xs)' }}>
                Đang xem: Nguồn {matchedIdx + 1} · Trang {matchedCitation.page}
              </span>
            )}
          </div>
        )}
      </div>

      {hasMultipleCitations && expanded && (
        <div
          className="tm-citation-popover"
          role="group"
          aria-label="Danh sách vùng nguồn trích dẫn"
          data-testid={`${itemKey}-citation-list`}
        >
          {citations.map((cit, citIdx) => {
            const citActive = isSameCitation(activeCitation, cit);
            const valid = isValidCitation(cit, documentId);
            const isOcr = getCitationSourceType(cit) === 'ocr';
            return (
              <div key={`${itemKey}-cit-${citIdx}`} className="tm-citation-popover__row">
                <Button
                  type="button"
                  size="sm"
                  variant={citActive ? 'primary' : 'secondary'}
                  className="tm-citation-btn"
                  aria-pressed={citActive}
                  disabled={!valid}
                  title={
                    !valid
                      ? 'Tọa độ nguồn trích dẫn không hợp lệ'
                      : isOcr
                        ? 'Nguồn OCR — bấm để đối chiếu trên tài liệu gốc'
                        : 'Nguồn văn bản PDF — bấm để xem vị trí trên tài liệu'
                  }
                  onClick={() => onSelectCitation(cit)}
                >
                  {`Nguồn ${citIdx + 1} · Trang ${cit.page}${isOcr ? ' (OCR)' : ''}`}
                </Button>
                <span className="tm-text-muted tm-citation-popover__quote">
                  “{cit.source_text}”
                </span>
              </div>
            );
          })}
        </div>
      )}

      {hasInvalidCitation && (
        <span className="tm-text-danger" style={{ fontSize: 'var(--text-xs)' }} role="status">
          Có vùng nguồn trích dẫn không hợp lệ, không thể định vị trên PDF.
        </span>
      )}
    </div>
  );
}

interface ItemWarningsProps {
  warningCodes?: string[];
}

function ItemWarnings({ warningCodes }: ItemWarningsProps) {
  if (!warningCodes || warningCodes.length === 0) {
    return null;
  }
  return (
    <div className="tm-extraction-warnings" role="note">
      <span className="tm-extraction-warnings__label">Lưu ý đối chiếu:</span>{' '}
      {warningCodes.map(formatWarningCode).join(' · ')}
    </div>
  );
}

function isFamilySubject(subject: string): boolean {
  const normalized = subject.trim().toLowerCase();
  return normalized.length > 0 && normalized !== 'bệnh nhân' && normalized !== 'benh nhan';
}

interface ExtractionItemCardProps {
  groupKey: ExtractionGroupKey;
  item: ExtractedItem;
  itemKey: string;
  documentId: string;
  activeCitation: Citation | null;
  onSelectCitation: (citation: Citation | null) => void;
  hideAssertionTag?: boolean;
}

function itemTitle({ value, metadata: meta }: ExtractedItem, group: ExtractionGroupKey) {
  if (!meta || !value.endsWith(')')) return value;
  const medication = group === 'medications';
  const parts = [
    meta.subject,
    medication && meta.formulation,
    meta.dose,
    medication && meta.frequency,
    medication && meta.route,
    group === 'allergies' && meta.reaction,
    group === 'test_times' && meta.test_name,
    meta.time,
    medication &&
      meta.status &&
      (meta.status === 'planned' ? 'Dự kiến' : MEDICATION_STATUS_META[meta.status]?.label),
    group === 'test_times' && meta.event && TEST_EVENT_LABELS[meta.event],
  ];
  // The API omits metadata already present in the title. Match only complete suffixes.
  let rest = value.slice(0, -1);
  for (const part of parts.reverse()) {
    if (!part) continue;
    const start = ' (' + part.trim();
    if (rest.endsWith(start) && rest.length > start.length) return rest.slice(0, -start.length);
    const next = ', ' + part.trim();
    if (rest.endsWith(next)) rest = rest.slice(0, -next.length);
  }
  return value;
}

function ExtractionItemCard({
  groupKey,
  item,
  itemKey,
  documentId,
  activeCitation,
  onSelectCitation,
  hideAssertionTag = false,
}: ExtractionItemCardProps) {
  const citations = getItemCitations(item);
  const active = citations.some((cit) => isSameCitation(activeCitation, cit));
  const meta = item.metadata;
  const assertionInfo = meta?.assertion ? ASSERTION_META[meta.assertion] : null;

  return (
    <li className={`tm-extraction-item ${active ? 'tm-extraction-item--active' : ''}`}>
      <div className="tm-extraction-item__header">
        <span className="tm-extraction-item__value">{itemTitle(item, groupKey)}</span>
        {!hideAssertionTag && assertionInfo && (
          <Badge variant={assertionInfo.variant}>{assertionInfo.label}</Badge>
        )}
      </div>

      {meta && (
        <div className="tm-extraction-meta">
          {groupKey === 'medical_history' && meta.subject && (
            <span className="tm-extraction-meta__chip">
              {isFamilySubject(meta.subject)
                ? `Tiền sử gia đình · ${meta.subject}`
                : `Tiền sử bản thân (${meta.subject})`}
            </span>
          )}
          {groupKey !== 'medical_history' && meta.subject && (
            <span className="tm-extraction-meta__chip">Chủ thể: {meta.subject}</span>
          )}
          {meta.dose && <span className="tm-extraction-meta__chip">Liều: {meta.dose}</span>}
          {groupKey === 'allergies' && meta.reaction && (
            <span className="tm-extraction-meta__chip">Phản ứng: {meta.reaction}</span>
          )}
          {groupKey === 'test_times' && meta.test_name && (
            <span className="tm-extraction-meta__chip">Xét nghiệm: {meta.test_name}</span>
          )}
          {groupKey === 'test_times' && meta.event && (
            <span className="tm-extraction-meta__chip">
              Mốc: {TEST_EVENT_LABELS[meta.event] ?? meta.event}
            </span>
          )}
          {meta.time && <span className="tm-extraction-meta__chip">Thời gian: {meta.time}</span>}
        </div>
      )}

      {meta && <ItemWarnings warningCodes={meta.warning_codes} />}

      <CitationControl
        item={item}
        itemKey={itemKey}
        documentId={documentId}
        activeCitation={activeCitation}
        onSelectCitation={onSelectCitation}
      />
    </li>
  );
}

interface FactTableProps {
  items: ExtractedItem[];
  documentId: string;
  activeCitation: Citation | null;
  onSelectCitation: (citation: Citation | null) => void;
  testIdPrefix: string;
}

function FactNotes({ item }: { item: ExtractedItem }) {
  const meta = item.metadata;
  const assertion =
    meta?.assertion && meta.assertion !== 'present' ? ASSERTION_META[meta.assertion] : null;
  return (
    <>
      {assertion && <Badge variant={assertion.variant}>{assertion.label}</Badge>}
      {meta && <ItemWarnings warningCodes={meta.warning_codes} />}
    </>
  );
}

function subjectLabel(subject?: string | null) {
  return subject && !['bn', 'bệnh nhân', 'người bệnh'].includes(subject.trim().toLowerCase()) ? (
    <small>Chủ thể: {subject}</small>
  ) : null;
}

function displayWords(text: string) {
  return text.normalize('NFC').toLowerCase().trim().replace(/\s+/g, ' ');
}

function repeatsForm(form?: string, dose?: string) {
  if (!form || !dose) return false;
  // Keep decimal separators intact: "5 mg" must not match "0,5 mg".
  const amount = displayWords(dose).split('/')[0].trim();
  const unit = displayWords(form);
  return amount === unit || amount.endsWith(' ' + unit);
}

function FactLink({
  item,
  itemKey,
  documentId,
  activeCitation,
  onSelectCitation,
  timeLabel,
}: CitationControlProps & { activeCitation: ViewerCitation | null; timeLabel?: string }) {
  const refs = getItemCitations(item);
  const valid = refs.filter((c) => isValidCitation(c, documentId));
  const pages = [...new Set(valid.map((c) => c.page))];
  const active =
    activeCitation?.selectedItem === itemKey &&
    valid.some((c) => isSameCitation(c, activeCitation));
  const label = timeLabel ?? itemTitle(item, 'medications');
  // Only prioritize existing validated regions. The first may be a shared heading.
  const clock = timeLabel?.match(/\b\d{1,2}:\d{2}\b/)?.[0];
  const targetText = displayWords(clock ?? label);
  const preferred = valid.find((c) => displayWords(c.source_text).includes(targetText));
  const page = active ? activeCitation.page : (preferred?.page ?? pages[0]);
  const date = timeLabel?.match(/^(.+?)\s+(\d{1,2}\/\d{1,2}\/\d{4})$/);
  const ocr = refs.some((c) => getCitationSourceType(c) === 'ocr');
  function select(target: number) {
    const regions = valid.filter((c) => c.page === target);
    const first = preferred?.page === target ? preferred : regions[0];
    if (first) {
      const relatedRegions = regions.filter((c) => c !== first);
      const selected: ViewerCitation = { ...first, selectedItem: itemKey, relatedRegions };
      onSelectCitation(selected);
    }
  }
  return (
    <>
      <button
        type="button"
        className="tm-fact-link"
        disabled={!valid.length}
        aria-pressed={active}
        title={ocr ? 'Xem nguồn OCR trên PDF' : 'Xem nguồn trên PDF'}
        onClick={() => select(page)}
      >
        {date ? (
          <>
            {date[1]} <small>{date[2]}</small>
          </>
        ) : (
          label
        )}
      </button>
      {pages.length > 1 && (
        <div>
          {pages.map((n) => (
            <button
              type="button"
              className="tm-fact-page"
              key={n}
              aria-pressed={active && page === n}
              onClick={() => select(n)}
            >
              Trang {n}
            </button>
          ))}
        </div>
      )}
      {ocr && <small>Nguồn OCR</small>}
      {valid.length !== refs.length && <small>Nguồn không hợp lệ</small>}
    </>
  );
}

function MedicationList({ items, testIdPrefix, ...viewer }: FactTableProps) {
  return (
    <div className="tm-fact-scroll" data-testid={`${testIdPrefix}-medication-list`}>
      <table className="tm-fact-table" aria-label="Thuốc">
        <thead>
          <tr>
            <th>Thuốc</th>
            <th>Liều mỗi lần</th>
            <th>Cách dùng</th>
            <th>Trạng thái</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item, idx) => {
            const m = item.metadata;
            const status = m?.status && MEDICATION_STATUS_META[m.status];
            const id = `${testIdPrefix}-medications-${idx}`;
            return (
              <tr key={id}>
                <th scope="row">
                  <FactLink item={item} itemKey={id} {...viewer} />
                  {m?.formulation && !repeatsForm(m.formulation, m.dose) && (
                    <small>{m.formulation}</small>
                  )}
                  {subjectLabel(m?.subject)}
                </th>
                <td>{m?.dose || '—'}</td>
                <td>
                  {m?.route || '—'}
                  <small>{m?.frequency || '—'}</small>
                </td>
                <td>
                  {status ? <Badge variant={status.variant}>{status.label}</Badge> : '—'}
                  {m?.time && <small>{m.time}</small>}
                  <FactNotes item={item} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const milestones = ['order', 'collection', 'result'] as const;
function TestTimes({ items, testIdPrefix, ...viewer }: FactTableProps) {
  const buckets = new Map<string, number[]>();
  const fallback: number[] = [];
  items.forEach((item, i) => {
    const m = item.metadata;
    if (!m?.test_name || !m.time || !m.event || m.event === 'unknown') {
      fallback.push(i);
      return;
    }
    const key = JSON.stringify([m.test_name, m.subject, item.citation.page]);
    const ids = buckets.get(key) ?? [];
    ids.push(i);
    buckets.set(key, ids);
  });
  // No episode ID in the API. Never pair repeated events by array position.
  const rows = Array.from(buckets.values()).flatMap((ids) =>
    new Set(ids.map((i) => items[i].metadata?.event)).size === ids.length
      ? [ids]
      : ids.map((i) => [i]),
  );
  return (
    <>
      {rows.length > 0 && (
        <div className="tm-fact-scroll">
          <table className="tm-fact-table" aria-label="Thời điểm xét nghiệm">
            <thead>
              <tr>
                <th>Xét nghiệm</th>
                {milestones.map((event) => (
                  <th key={event}>{TEST_EVENT_LABELS[event]}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((ids) => {
                const meta = items[ids[0]].metadata;
                return (
                  <tr key={ids[0]}>
                    <th scope="row">
                      {meta?.test_name
                        ? meta.test_name.replace(/^xét nghiệm\s+/i, '').trim() || meta.test_name
                        : meta?.test_name}
                      {subjectLabel(meta?.subject)}
                    </th>
                    {milestones.map((event) => {
                      const idx = ids.find((i) => items[i].metadata?.event === event);
                      if (idx === undefined) return <td key={event}>—</td>;
                      const item = items[idx];
                      return (
                        <td key={event}>
                          <FactLink
                            item={item}
                            itemKey={`${testIdPrefix}-test_times-${idx}`}
                            timeLabel={item.metadata?.time ?? undefined}
                            {...viewer}
                          />
                          <FactNotes item={item} />
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {fallback.length > 0 && (
        <ul className="tm-extraction-list">
          {fallback.map((i) => (
            <ExtractionItemCard
              key={i}
              groupKey="test_times"
              item={items[i]}
              itemKey={`${testIdPrefix}-test_times-${i}`}
              {...viewer}
            />
          ))}
        </ul>
      )}
    </>
  );
}

interface PageIssuesBannerProps {
  pageIssues?: PageIssue[];
  missingPages?: boolean;
  onJumpToPage?: (page: number) => void;
}

function PageIssuesBanner({ pageIssues, missingPages, onJumpToPage }: PageIssuesBannerProps) {
  const hasIssues = Boolean(pageIssues && pageIssues.length > 0);
  if (!hasIssues && !missingPages) {
    return null;
  }

  return (
    <Alert variant="warning">
      <div className="tm-page-issues" data-testid="extraction-page-issues">
        <strong>Cảnh báo chất lượng đọc tài liệu:</strong>
        <ul className="tm-page-issues__list">
          {missingPages && <li>Hồ sơ có dấu hiệu thiếu trang.</li>}
          {pageIssues?.map((issue, idx) => (
            <li key={`page-issue-${issue.page}-${idx}`} className="tm-page-issues__item">
              <span>
                Trang {issue.page}{' '}
                {issue.quality === 'unreadable' ? 'không đọc được' : 'có chất lượng đọc thấp'} (
                {formatPageIssueReason(issue.reason)}).
              </span>
              {onJumpToPage && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => onJumpToPage(issue.page)}
                >
                  Xem trang {issue.page}
                </Button>
              )}
            </li>
          ))}
        </ul>
      </div>
    </Alert>
  );
}

interface ExtractionGroupListProps {
  groups: ExtractionGroups;
  groupStatus?: Record<ExtractionGroupKey, ExtractionGroupStatus>;
  documentId: string;
  activeCitation: Citation | null;
  onSelectCitation: (citation: Citation | null) => void;
  testIdPrefix?: string;
}

function ExtractionGroupList({
  groups,
  groupStatus,
  documentId,
  activeCitation,
  onSelectCitation,
  testIdPrefix = 'extraction',
}: ExtractionGroupListProps) {
  return (
    <div className="tm-extraction-groups">
      {EXTRACTION_GROUP_ORDER.map(({ key, label }) => {
        const items = groups[key] ?? [];
        const status: ExtractionGroupStatus =
          groupStatus?.[key] ?? (items.length > 0 ? 'documented' : 'not_mentioned');
        const statusMeta = groupStatus ? GROUP_STATUS_META[status] : null;

        const hasSymptomMetadata =
          key === 'symptoms' && items.some((item) => Boolean(item.metadata?.assertion));

        return (
          <section
            key={key}
            className="tm-extraction-group"
            aria-label={label}
            data-testid={`${testIdPrefix}-group-${key}`}
          >
            <div className="tm-extraction-group__header">
              <h3 className="tm-extraction-group__title">{label}</h3>
              {statusMeta && <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>}
            </div>

            {status === 'partial' && (
              <p className="tm-extraction-group__partial-note" role="note">
                Nhóm {label.toLowerCase()} mới có kết quả một phần; một số thông tin chưa xác minh
                được.
              </p>
            )}

            {status === 'unverified' ? (
              <p className="tm-text-muted" style={{ margin: 0, fontSize: 'var(--text-sm)' }}>
                Chưa xác định được
              </p>
            ) : status === 'not_mentioned' || items.length === 0 ? (
              status === 'partial' ? null : (
                <p className="tm-text-muted" style={{ margin: 0, fontSize: 'var(--text-sm)' }}>
                  Chưa có dữ liệu
                </p>
              )
            ) : key === 'medications' ? (
              <MedicationList
                items={items}
                documentId={documentId}
                activeCitation={activeCitation}
                onSelectCitation={onSelectCitation}
                testIdPrefix={testIdPrefix}
              />
            ) : key === 'test_times' ? (
              <TestTimes
                items={items}
                documentId={documentId}
                activeCitation={activeCitation}
                onSelectCitation={onSelectCitation}
                testIdPrefix={testIdPrefix}
              />
            ) : hasSymptomMetadata ? (
              <div className="tm-symptom-subgroups">
                {ASSERTION_GROUP_ORDER.map((assertion) => {
                  const groupItems = items
                    .map((item, idx) => ({ item, idx }))
                    .filter(({ item }) => (item.metadata?.assertion ?? 'present') === assertion);
                  if (groupItems.length === 0) {
                    return null;
                  }
                  const assertionInfo = ASSERTION_META[assertion];
                  return (
                    <div key={`${key}-${assertion}`} className="tm-symptom-subgroup">
                      <div className="tm-symptom-subgroup__title">{assertionInfo.label}</div>
                      <ul className="tm-extraction-list">
                        {groupItems.map(({ item, idx }) => (
                          <ExtractionItemCard
                            key={`${key}-${idx}`}
                            groupKey={key}
                            item={item}
                            itemKey={`${testIdPrefix}-${key}-${idx}`}
                            documentId={documentId}
                            activeCitation={activeCitation}
                            onSelectCitation={onSelectCitation}
                            hideAssertionTag
                          />
                        ))}
                      </ul>
                    </div>
                  );
                })}
              </div>
            ) : (
              <ul className="tm-extraction-list">
                {items.map((item, idx) => (
                  <ExtractionItemCard
                    key={`${key}-${idx}`}
                    groupKey={key}
                    item={item}
                    itemKey={`${testIdPrefix}-${key}-${idx}`}
                    documentId={documentId}
                    activeCitation={activeCitation}
                    onSelectCitation={onSelectCitation}
                  />
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}

export function StructuredRecordPanel({
  caseId,
  documentId,
  activeCitation,
  onSelectCitation,
  onJumpToPage,
  onCaseLostAccess,
}: StructuredRecordPanelProps) {
  const { authorizedRequest } = useAuth();
  const [state, setState] = useState<ExtractionState | null>(null);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState(false);
  const [requestError, setRequestError] = useState<string | null>(null);
  const autoTriggeredForDocRef = useRef<string | null>(null);
  const processingRef = useRef(false);
  const processRequestIdRef = useRef(0);
  const processAbortControllerRef = useRef<AbortController | null>(null);
  const activeContextRef = useRef(`${caseId}:${documentId}`);

  useEffect(() => {
    activeContextRef.current = `${caseId}:${documentId}`;
    return () => {
      processAbortControllerRef.current?.abort();
      processAbortControllerRef.current = null;
      processingRef.current = false;
    };
  }, [caseId, documentId]);

  const runProcess = useCallback(
    async (userActivity: boolean, signal?: AbortSignal) => {
      if (processingRef.current) {
        return;
      }
      const expectedContext = `${caseId}:${documentId}`;
      const requestId = ++processRequestIdRef.current;
      const localController = new AbortController();
      processAbortControllerRef.current?.abort();
      processAbortControllerRef.current = localController;

      const onExternalAbort = () => localController.abort();
      if (signal) {
        if (signal.aborted) {
          localController.abort();
        } else {
          signal.addEventListener('abort', onExternalAbort, { once: true });
        }
      }

      processingRef.current = true;
      setProcessing(true);
      setRequestError(null);
      try {
        const result = await authorizedRequest((token) =>
          processExtraction(token, caseId, documentId, {
            userActivity,
            signal: localController.signal,
          }),
        );
        if (!localController.signal.aborted && activeContextRef.current === expectedContext) {
          setState(result);
        }
      } catch (err: unknown) {
        if (
          localController.signal.aborted ||
          activeContextRef.current !== expectedContext ||
          (err instanceof Error && err.name === 'AbortError')
        ) {
          return;
        }
        if (
          err instanceof ApiClientError &&
          (err.status === 404 || (err.status === 403 && err.code !== 'EXTRACTION_NOT_ALLOWED'))
        ) {
          onCaseLostAccess?.();
          return;
        }
        // Refresh GET state so preserved results and last_attempt metadata stay synchronized.
        try {
          const latest = await authorizedRequest((token) =>
            getExtraction(token, caseId, documentId, {
              userActivity: false,
              signal: localController.signal,
            }),
          );
          if (!localController.signal.aborted && activeContextRef.current === expectedContext) {
            setState(latest);
            if (latest.status !== 'failed') {
              const hasAttemptError =
                latest.last_attempt?.status === 'failed' &&
                latest.last_attempt.error_code ===
                  (err instanceof ApiClientError ? err.code : null);
              if (!hasAttemptError) {
                setRequestError(formatMedicalRecordError(err));
              }
            }
          }
        } catch {
          if (!localController.signal.aborted && activeContextRef.current === expectedContext) {
            onSelectCitation(null);
            setRequestError(formatMedicalRecordError(err));
          }
        }
      } finally {
        signal?.removeEventListener('abort', onExternalAbort);
        if (processRequestIdRef.current === requestId) {
          processingRef.current = false;
          if (processAbortControllerRef.current === localController) {
            processAbortControllerRef.current = null;
          }
        }
        if (!localController.signal.aborted && activeContextRef.current === expectedContext) {
          setProcessing(false);
        }
      }
    },
    [authorizedRequest, caseId, documentId, onCaseLostAccess, onSelectCitation],
  );

  const loadInitial = useCallback(
    async (signal?: AbortSignal) => {
      const expectedContext = `${caseId}:${documentId}`;
      setLoading(true);
      setRequestError(null);
      // CaseDetailPage owns the selection, including navigation from report evidence.
      setState(null);
      try {
        const current = await authorizedRequest((token) =>
          getExtraction(token, caseId, documentId, { userActivity: false, signal }),
        );
        if (signal?.aborted || activeContextRef.current !== expectedContext) {
          return;
        }
        if (current.status === 'not_started' && autoTriggeredForDocRef.current !== documentId) {
          autoTriggeredForDocRef.current = documentId;
          setLoading(false);
          await runProcess(false, signal);
          return;
        }
        setState(current);
      } catch (err: unknown) {
        if (
          signal?.aborted ||
          activeContextRef.current !== expectedContext ||
          (err instanceof Error && err.name === 'AbortError')
        ) {
          return;
        }
        if (err instanceof ApiClientError && (err.status === 404 || err.status === 403)) {
          onCaseLostAccess?.();
          return;
        }
        setRequestError(formatMedicalRecordError(err));
      } finally {
        if (!signal?.aborted && activeContextRef.current === expectedContext) {
          setLoading(false);
        }
      }
    },
    [authorizedRequest, caseId, documentId, onCaseLostAccess, runProcess],
  );

  useEffect(() => {
    const controller = new AbortController();
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) {
        return loadInitial(controller.signal);
      }
      return undefined;
    });
    return () => controller.abort();
  }, [loadInitial]);

  const groupsToRender: ExtractionGroups | null =
    state?.status === 'succeeded'
      ? state.groups
      : state?.status === 'no_fixture'
        ? EMPTY_GROUPS
        : null;

  const activeSource = state?.source ?? 'mock';
  const providerBadge = state?.source === 'mock' ? <Badge variant="neutral">Mock AI</Badge> : null;

  const hasPreservedLastAttemptError =
    state !== null &&
    (state.status === 'succeeded' || state.status === 'no_fixture') &&
    state.last_attempt?.status === 'failed';

  return (
    <Card>
      <CardHeader
        title="Hồ sơ có cấu trúc (5 nhóm)"
        subtitle="Chỉ hỗ trợ bác sĩ chuẩn bị hội chẩn, không thay thế chẩn đoán lâm sàng."
        actions={providerBadge}
      />
      <CardBody>
        {loading || processing ? (
          <LoadingState
            message={
              processing
                ? `Đang xử lý trích xuất ${activeSource === 'gemini' ? 'Gemini AI' : 'AI'} trên PDF đã lưu...`
                : 'Đang tải kết quả trích xuất...'
            }
          />
        ) : requestError && !state ? (
          <ErrorState message={requestError} onRetry={() => void loadInitial()} />
        ) : state?.status === 'failed' || state?.status === 'partial' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {requestError && <Alert variant="danger">{requestError}</Alert>}
            {state.last_attempt?.partial ? (
              <Alert variant="warning">
                <strong>Kết quả phân tích chưa hoàn chỉnh.</strong> Một số thông tin chưa xác minh
                được. Vui lòng đối chiếu hồ sơ gốc.
              </Alert>
            ) : (
              <Alert variant={state.error.code === 'UNSUPPORTED_DOCUMENT' ? 'warning' : 'danger'}>
                <strong>
                  {state.error.code === 'UNSUPPORTED_DOCUMENT'
                    ? 'Tài liệu chưa được hỗ trợ hoặc không đọc được:'
                    : `Lỗi xử lý ${state.source === 'gemini' ? 'Gemini AI' : 'Mock AI'} (${state.error.code}):`}
                </strong>{' '}
                {formatFailedCode(state.error.code, state.source)}
              </Alert>
            )}
            {state.error.retryable && (
              <div>
                <Button type="button" disabled={processing} onClick={() => void runProcess(true)}>
                  Thử xử lý lại
                </Button>
              </div>
            )}
            {state.last_attempt?.partial && (
              <div
                className="tm-partial-section"
                data-testid="partial-extraction-section"
                style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}
              >
                <PageIssuesBanner
                  pageIssues={state.last_attempt.partial.page_issues}
                  missingPages={state.last_attempt.partial.missing_pages}
                  onJumpToPage={onJumpToPage}
                />
                <p className="tm-text-muted" style={{ margin: 0, fontSize: 'var(--text-xs)' }}>
                  Chỉ dữ kiện có nguồn và không bị cảnh báo mới được dùng cho bản nháp. Bác sĩ cần
                  đối chiếu phần thiếu trước khi xác nhận.
                </p>
                <ExtractionGroupList
                  groups={state.last_attempt.partial.groups}
                  groupStatus={state.last_attempt.partial.group_status}
                  documentId={documentId}
                  activeCitation={activeCitation}
                  onSelectCitation={onSelectCitation}
                  testIdPrefix="partial"
                />
              </div>
            )}
          </div>
        ) : state?.status === 'not_started' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {requestError && <Alert variant="danger">{requestError}</Alert>}
            <Alert variant="info">
              {state.source === 'gemini'
                ? 'Chưa chạy trích xuất Gemini AI cho tài liệu này.'
                : 'Chưa chạy trích xuất Mock AI cho tài liệu này.'}
            </Alert>
            <div>
              <Button type="button" disabled={processing} onClick={() => void runProcess(true)}>
                {state.source === 'gemini' ? 'Chạy trích xuất AI' : 'Chạy Mock AI'}
              </Button>
            </div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {requestError && <Alert variant="danger">{requestError}</Alert>}

            {state?.configuration_changed && state.configured_source && (
              <Alert variant="warning">
                Cấu hình trích xuất hiện tại ({getProviderLabel(state.configured_source)}) khác với
                nguồn đã tạo kết quả đang lưu ({getProviderLabel(state.source)}). Kết quả cũ vẫn
                được giữ nguyên.{' '}
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={processing}
                  onClick={() => void runProcess(true)}
                >
                  Cập nhật theo cấu hình mới
                </Button>
              </Alert>
            )}

            {state?.stale && !state.configuration_changed && (
              <Alert variant="warning">
                Kết quả trích xuất này đã cũ so với phiên bản pipeline hiện tại.{' '}
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={processing}
                  onClick={() => void runProcess(true)}
                >
                  Trích xuất lại
                </Button>
              </Alert>
            )}

            {hasPreservedLastAttemptError && state?.last_attempt && (
              <Alert variant="warning">
                <strong>
                  Lần xử lý gần nhất thất bại ({state.last_attempt.error_code ?? 'UNKNOWN'}):
                </strong>{' '}
                {state.last_attempt.partial
                  ? 'Kết quả phân tích mới chưa hoàn chỉnh. Một số thông tin chưa xác minh được.'
                  : formatFailedCode(
                      state.last_attempt.error_code ?? 'EXTRACTION_UNAVAILABLE',
                      state.last_attempt.source,
                    )}{' '}
                Kết quả hợp lệ trước đó vẫn được giữ nguyên.{' '}
                {(!state.last_attempt.error_code ||
                  !NON_RETRYABLE_ATTEMPT_ERRORS.has(state.last_attempt.error_code)) && (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={processing}
                    onClick={() => void runProcess(true)}
                  >
                    Thử xử lý lại
                  </Button>
                )}
              </Alert>
            )}

            {state?.status === 'no_fixture' && (
              <Alert variant="warning">Không có dữ liệu Mock AI cho hồ sơ này</Alert>
            )}

            {groupsToRender && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                {hasPreservedLastAttemptError && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <Badge variant="success">Kết quả thành công trước đó đang sử dụng</Badge>
                  </div>
                )}
                <ExtractionGroupList
                  groups={groupsToRender}
                  documentId={documentId}
                  activeCitation={activeCitation}
                  onSelectCitation={onSelectCitation}
                />
              </div>
            )}

            {hasPreservedLastAttemptError && state?.last_attempt?.partial && (
              <div
                className="tm-partial-section"
                data-testid="partial-extraction-section"
                style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}
              >
                <Alert variant="warning">
                  <strong>Kết quả phân tích một phần (lần thử mới nhất — chưa hoàn chỉnh):</strong>{' '}
                  Tách biệt với kết quả thành công trước đó và không được dùng để tạo báo cáo hội
                  chẩn.
                </Alert>
                <PageIssuesBanner
                  pageIssues={state.last_attempt.partial.page_issues}
                  missingPages={state.last_attempt.partial.missing_pages}
                  onJumpToPage={onJumpToPage}
                />
                <ExtractionGroupList
                  groups={state.last_attempt.partial.groups}
                  groupStatus={state.last_attempt.partial.group_status}
                  documentId={documentId}
                  activeCitation={activeCitation}
                  onSelectCitation={onSelectCitation}
                  testIdPrefix="partial"
                />
              </div>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}
