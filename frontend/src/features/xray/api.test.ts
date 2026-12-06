import { describe, expect, it, vi } from 'vitest';
import { ApiClientError } from '../authentication/apiClient';
import {
  formatXrayError,
  getCurrentXrayImage,
  getXrayAnalysis,
  processXrayAnalysis,
  readXrayImageContent,
  replaceCurrentXrayImage,
  uploadXrayImage,
} from './api';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Feature 004 X-ray API client', () => {
  it('calls getCurrentXrayImage on GET /api/medical-record/cases/{caseId}/xray', async () => {
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse({ image: null }));
    const controller = new AbortController();

    const res = await getCurrentXrayImage('tok-1', 'case-1', {
      fetchFn,
      signal: controller.signal,
    });

    expect(res).toEqual({ image: null });
    expect(fetchFn).toHaveBeenCalledWith(
      '/api/medical-record/cases/case-1/xray',
      expect.objectContaining({
        method: 'GET',
        headers: expect.objectContaining({
          Authorization: 'Bearer tok-1',
          Accept: 'application/json',
        }),
      }),
    );
  });

  it('uploads X-ray image with octet-stream body, X-CSRF-Protection, and X-Xray-PA=true', async () => {
    const fakeResponse = { image: { imageId: 'img-1' } };
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse(fakeResponse, 201));
    const file = new File([new Uint8Array([137, 80, 78, 71])], 'cxr.png', { type: 'image/png' });

    const res = await uploadXrayImage('tok-1', 'case-1', file, true, { fetchFn });

    expect(res).toEqual(fakeResponse);
    const [path, init] = fetchFn.mock.calls[0];
    expect(path).toBe('/api/medical-record/cases/case-1/xray');
    expect(init.method).toBe('POST');
    expect(init.headers['X-CSRF-Protection']).toBe('1');
    expect(init.headers['X-Xray-PA']).toBe('true');
    expect(init.headers['Content-Type']).toBe('application/octet-stream');
    expect(init.body).toBe(file);
  });

  it('replaces X-ray image on PUT /api/medical-record/cases/{caseId}/xray/{imageId}', async () => {
    const fakeResponse = { image: { imageId: 'img-2' } };
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse(fakeResponse, 200));
    const file = new File([new Uint8Array([255, 216, 255])], 'cxr2.jpg', { type: 'image/jpeg' });

    const res = await replaceCurrentXrayImage('tok-1', 'case-1', 'img-1', file, true, { fetchFn });

    expect(res).toEqual(fakeResponse);
    const [path, init] = fetchFn.mock.calls[0];
    expect(path).toBe('/api/medical-record/cases/case-1/xray/img-1');
    expect(init.method).toBe('PUT');
    expect(init.headers['X-Xray-PA']).toBe('true');
  });

  it('reads X-ray PNG bytes with Accept: image/png and Blob return', async () => {
    const pngResp = new Response(new Uint8Array([137, 80, 78, 71]), {
      status: 200,
      headers: { 'Content-Type': 'image/png' },
    });
    const fetchFn = vi.fn().mockResolvedValue(pngResp);

    const blob = await readXrayImageContent('tok-1', 'case-1', 'img-1', { fetchFn });

    expect(blob.size).toBe(4);
    expect(blob.type).toBe('image/png');
    const [path, init] = fetchFn.mock.calls[0];
    expect(path).toBe('/api/medical-record/cases/case-1/xray/img-1/content');
    expect(init.headers.Accept).toBe('image/png');
  });

  it('calls getXrayAnalysis and processXrayAnalysis on expected endpoints', async () => {
    const analysis = { imageId: 'img-1', status: 'not_started' };
    const fetchFn = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(analysis))
      .mockResolvedValueOnce(jsonResponse(analysis));

    await getXrayAnalysis('tok-1', 'case-1', 'img-1', { fetchFn });
    expect(fetchFn.mock.calls[0][0]).toBe('/api/medical-record/cases/case-1/xray/img-1/analysis');

    await processXrayAnalysis('tok-1', 'case-1', 'img-1', 'run', { fetchFn });
    expect(fetchFn.mock.calls[1][0]).toBe('/api/medical-record/cases/case-1/xray/img-1/analysis');
    expect(fetchFn.mock.calls[1][1].method).toBe('POST');
    expect(fetchFn.mock.calls[1][1].headers['X-CSRF-Protection']).toBe('1');
    expect(fetchFn.mock.calls[1][1].body).toBe(JSON.stringify({ intent: 'run' }));
  });

  it('maps X-ray backend error codes to Vietnamese user-facing messages', () => {
    const makeErr = (code: string, status = 400) =>
      new ApiClientError({
        status,
        code,
        category: 'validation',
        kind: 'http',
        message: 'raw',
      });

    expect(formatXrayError(makeErr('REPLACE_NOT_ALLOWED', 409))).toContain('thay ảnh');
    expect(formatXrayError(makeErr('UNSUPPORTED_XRAY_FORMAT', 400))).toContain('PNG hoặc JPEG');
    expect(formatXrayError(makeErr('XRAY_PA_CONFIRMATION_REQUIRED', 400))).toContain('PA');
    expect(formatXrayError(makeErr('ACCESS_DENIED', 403))).toContain('quyền');
    expect(formatXrayError(makeErr('STORAGE_UNAVAILABLE', 503))).toContain('Kho lưu trữ');
    expect(formatXrayError(new Error('raw error'))).toBe('Đã xảy ra lỗi không xác định.');
  });
});
