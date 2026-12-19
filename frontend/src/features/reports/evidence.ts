import type { Citation as MedicalRecordCitation } from '../medical-record/apiClient';
import type { XrayAnalysis, XrayImageMetadata, XrayLabel } from '../xray/api';
import type { Evidence } from './api';

export type CitationResolution =
  { ok: true; citation: MedicalRecordCitation } | { ok: false; reason: string };

export type XrayNavigationResolution =
  | { ok: true; imageId: string; attemptId: string; label: XrayLabel }
  | { ok: false; reason: string };

export function canNavigateEvidence(evidence: Evidence): boolean {
  if (evidence.availability !== 'available') {
    return false;
  }
  if (evidence.kind === 'citation') {
    return evidence.citation !== null;
  }
  return evidence.xray !== null;
}

export function resolveCitationNavigation(
  evidence: Evidence,
  activeCase: { id: string; document: { id: string } | null } | null,
): CitationResolution {
  if (evidence.availability !== 'available' || evidence.kind !== 'citation' || !evidence.citation) {
    return {
      ok: false,
      reason: 'Trích dẫn hồ sơ bệnh án không còn khả dụng để mở.',
    };
  }
  if (!activeCase?.document || activeCase.document.id !== evidence.citation.documentId) {
    return {
      ok: false,
      reason: 'Tài liệu PDF gốc đã thay đổi hoặc không còn khớp với phiên bản trích dẫn.',
    };
  }
  return {
    ok: true,
    citation: {
      document_id: evidence.citation.documentId,
      page: evidence.citation.page,
      source_text: evidence.citation.sourceText,
      rect: evidence.citation.rect,
      source_type: evidence.citation.sourceType === 'ocr' ? 'ocr' : 'native',
    },
  };
}

export function resolveXrayNavigation(
  evidence: Evidence,
  currentImage: Pick<XrayImageMetadata, 'imageId'> | null,
  currentAnalysis: Pick<XrayAnalysis, 'imageId' | 'status'> | null,
): XrayNavigationResolution {
  if (evidence.availability !== 'available' || evidence.kind !== 'xray' || !evidence.xray) {
    return {
      ok: false,
      reason: 'Bằng chứng X-quang không còn khả dụng để mở.',
    };
  }
  if (!currentImage || currentImage.imageId !== evidence.xray.imageId) {
    return {
      ok: false,
      reason: 'Ảnh X-quang hiện tại của ca không khớp với ảnh trong phiên bản báo cáo này.',
    };
  }
  if (!currentAnalysis || currentAnalysis.imageId !== evidence.xray.imageId) {
    return {
      ok: false,
      reason: 'Kết quả phân tích X-quang không khớp với định danh ảnh của bằng chứng.',
    };
  }
  if (currentAnalysis.status !== 'succeeded') {
    return {
      ok: false,
      reason: 'Kết quả phân tích X-quang hiện tại chưa hoàn tất hợp lệ để mở vùng quan tâm.',
    };
  }
  return {
    ok: true,
    imageId: evidence.xray.imageId,
    attemptId: evidence.xray.attemptId,
    label: evidence.xray.label,
  };
}
