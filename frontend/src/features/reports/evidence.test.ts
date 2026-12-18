import { describe, expect, it } from 'vitest';
import type { Evidence } from './api';
import { canNavigateEvidence, resolveCitationNavigation, resolveXrayNavigation } from './evidence';

const DOC_ID = '11111111-1111-4111-8111-111111111111';
const IMG_ID = '22222222-2222-4222-8222-222222222222';
const ATT_ID = '33333333-3333-4333-8333-333333333333';

const CITATION_EVIDENCE: Evidence = {
  id: 'ev-med-1',
  kind: 'citation',
  availability: 'available',
  citation: {
    documentId: DOC_ID,
    page: 2,
    sourceText: 'Ho khan 5 ngày',
    rect: { left: 0.1, top: 0.2, right: 0.5, bottom: 0.3 },
  },
  xray: null,
};

const XRAY_EVIDENCE: Evidence = {
  id: 'ev-xray-1',
  kind: 'xray',
  availability: 'available',
  citation: null,
  xray: {
    imageId: IMG_ID,
    attemptId: ATT_ID,
    label: 'Cardiomegaly',
    score: 0.78,
    rois: [{ id: 'roi-1', x: 0.3, y: 0.4, width: 0.2, height: 0.2 }],
  },
};

describe('Feature 005 Evidence navigation helpers', () => {
  it('enables navigation only when availability is available', () => {
    expect(canNavigateEvidence(CITATION_EVIDENCE)).toBe(true);
    expect(canNavigateEvidence({ ...CITATION_EVIDENCE, availability: 'unavailable' })).toBe(false);
    expect(canNavigateEvidence(XRAY_EVIDENCE)).toBe(true);
    expect(canNavigateEvidence({ ...XRAY_EVIDENCE, availability: 'unavailable' })).toBe(false);
  });

  it('resolves citation navigation to matching document and page/rect', () => {
    const ok = resolveCitationNavigation(CITATION_EVIDENCE, {
      id: 'case-1',
      document: { id: DOC_ID },
    });
    expect(ok).toEqual({
      ok: true,
      citation: {
        document_id: DOC_ID,
        page: 2,
        source_text: 'Ho khan 5 ngày',
        rect: { left: 0.1, top: 0.2, right: 0.5, bottom: 0.3 },
        source_type: 'native',
      },
    });
  });

  it('preserves ocr sourceType when resolving citation navigation', () => {
    const ocrEvidence: Evidence = {
      ...CITATION_EVIDENCE,
      citation: {
        ...CITATION_EVIDENCE.citation!,
        sourceType: 'ocr',
      },
    };
    const ok = resolveCitationNavigation(ocrEvidence, {
      id: 'case-1',
      document: { id: DOC_ID },
    });
    expect(ok).toEqual({
      ok: true,
      citation: {
        document_id: DOC_ID,
        page: 2,
        source_text: 'Ho khan 5 ngày',
        rect: { left: 0.1, top: 0.2, right: 0.5, bottom: 0.3 },
        source_type: 'ocr',
      },
    });
  });

  it('rejects citation navigation when document changed or is unavailable', () => {
    const replaced = resolveCitationNavigation(CITATION_EVIDENCE, {
      id: 'case-1',
      document: { id: '99999999-9999-4999-8999-999999999999' },
    });
    expect(replaced.ok).toBe(false);

    const unavailable = resolveCitationNavigation(
      { ...CITATION_EVIDENCE, availability: 'unavailable' },
      { id: 'case-1', document: { id: DOC_ID } },
    );
    expect(unavailable.ok).toBe(false);
  });

  it('resolves xray navigation only when current image matches historical imageId', () => {
    const ok = resolveXrayNavigation(
      XRAY_EVIDENCE,
      { imageId: IMG_ID },
      { imageId: IMG_ID, status: 'succeeded' },
    );
    expect(ok).toEqual({
      ok: true,
      imageId: IMG_ID,
      attemptId: ATT_ID,
      label: 'Cardiomegaly',
    });

    const replacedImage = resolveXrayNavigation(
      XRAY_EVIDENCE,
      { imageId: '88888888-8888-4888-8888-888888888888' },
      null,
    );
    expect(replacedImage.ok).toBe(false);

    const unavailable = resolveXrayNavigation(
      { ...XRAY_EVIDENCE, availability: 'unavailable' },
      { imageId: IMG_ID },
      { imageId: IMG_ID, status: 'succeeded' },
    );
    expect(unavailable.ok).toBe(false);
  });

  it('rejects xray navigation when analysis is missing or not succeeded', () => {
    expect(resolveXrayNavigation(XRAY_EVIDENCE, { imageId: IMG_ID }, null).ok).toBe(false);

    for (const status of ['not_started', 'in_progress', 'no_fixture', 'failed'] as const) {
      const result = resolveXrayNavigation(
        XRAY_EVIDENCE,
        { imageId: IMG_ID },
        { imageId: IMG_ID, status },
      );
      expect(result.ok).toBe(false);
    }

    const mismatchedAnalysis = resolveXrayNavigation(
      XRAY_EVIDENCE,
      { imageId: IMG_ID },
      { imageId: '99999999-9999-4999-8999-999999999999', status: 'succeeded' },
    );
    expect(mismatchedAnalysis.ok).toBe(false);
  });
});
