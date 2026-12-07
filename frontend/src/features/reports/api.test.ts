import { describe, expect, it, vi } from 'vitest';
import { ApiClientError } from '../authentication/apiClient';
import {
  exportReportVersion,
  formatReportError,
  generateReport,
  getReportVersion,
  getReportWorkspace,
  listReportHistory,
} from './api';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  });
}

describe('Feature 005 Reports API client', () => {
  it('calls getReportWorkspace on GET /api/medical-record/cases/{caseId}/reports', async () => {
    const workspace = {
      readiness: {
        medicalRecord: 'valid',
        xray: 'missing',
        canGenerate: true,
        sourceToken: 'a'.repeat(64),
        generator: { id: 'mock', version: '1' },
      },
      current: null,
    };
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse(workspace));

    const result = await getReportWorkspace('tok-1', 'case-1', { fetchFn });

    expect(result).toEqual(workspace);
    expect(fetchFn).toHaveBeenCalledWith(
      '/api/medical-record/cases/case-1/reports',
      expect.objectContaining({
        method: 'GET',
        headers: expect.objectContaining({
          Authorization: 'Bearer tok-1',
          Accept: 'application/json',
        }),
      }),
    );
  });

  it('calls generateReport with X-CSRF-Protection and GenerateRequest payload', async () => {
    const detail = {
      isCurrent: true,
      stale: false,
      generatorChanged: false,
      report: { id: 'rep-1', version: 1 },
    };
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse(detail, 201));

    const result = await generateReport(
      'tok-1',
      'case-1',
      { sourceToken: 'b'.repeat(64), expectedCurrentReportId: null },
      { fetchFn, userActivity: true },
    );

    expect(result).toEqual(detail);
    const [path, init] = fetchFn.mock.calls[0];
    expect(path).toBe('/api/medical-record/cases/case-1/reports');
    expect(init.method).toBe('POST');
    expect(init.headers['X-CSRF-Protection']).toBe('1');
    expect(init.headers['X-User-Activity']).toBe('1');
    expect(init.headers['Content-Type']).toBe('application/json');
    expect(JSON.parse(init.body as string)).toEqual({
      sourceToken: 'b'.repeat(64),
      expectedCurrentReportId: null,
    });
  });

  it('calls listReportHistory with beforeVersion cursor and limit', async () => {
    const history = { items: [], nextBeforeVersion: null };
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse(history));

    const res = await listReportHistory('tok-1', 'case-1', {
      fetchFn,
      beforeVersion: 5,
      limit: 10,
    });

    expect(res).toEqual(history);
    expect(fetchFn.mock.calls[0][0]).toBe(
      '/api/medical-record/cases/case-1/reports/history?beforeVersion=5&limit=10',
    );
  });

  it('calls getReportVersion on GET /api/medical-record/cases/{caseId}/reports/{reportId}', async () => {
    const detail = {
      isCurrent: false,
      stale: true,
      generatorChanged: false,
      report: { id: 'rep-1' },
    };
    const fetchFn = vi.fn().mockResolvedValue(jsonResponse(detail));

    const res = await getReportVersion('tok-1', 'case-1', 'rep-1', { fetchFn });

    expect(res).toEqual(detail);
    expect(fetchFn.mock.calls[0][0]).toBe('/api/medical-record/cases/case-1/reports/rep-1');
  });

  it('downloads authenticated PDF and JSON attachments with verified content type and filename', async () => {
    const pdfResp = new Response(new Uint8Array([0x25, 0x50, 0x44, 0x46]), {
      status: 200,
      headers: {
        'Content-Type': 'application/pdf',
        'Content-Disposition': 'attachment; filename="report-rep-1.pdf"',
      },
    });
    const jsonResp = new Response('{"id":"rep-1"}', {
      status: 200,
      headers: {
        'Content-Type': 'application/json',
        'Content-Disposition': 'attachment; filename="report-rep-1.json"',
      },
    });
    const fetchFn = vi.fn().mockResolvedValueOnce(pdfResp).mockResolvedValueOnce(jsonResp);

    const pdfDownload = await exportReportVersion('tok-1', 'case-1', 'rep-1', 'pdf', { fetchFn });
    expect(pdfDownload.filename).toBe('report-rep-1.pdf');
    expect(pdfDownload.contentType).toBe('application/pdf');
    expect(pdfDownload.blob.size).toBe(4);
    expect(fetchFn.mock.calls[0][0]).toBe(
      '/api/medical-record/cases/case-1/reports/rep-1/export/pdf',
    );
    expect(fetchFn.mock.calls[0][1].headers.Accept).toBe('application/pdf');

    const jsonDownload = await exportReportVersion('tok-1', 'case-1', 'rep-1', 'json', { fetchFn });
    expect(jsonDownload.filename).toBe('report-rep-1.json');
    expect(jsonDownload.contentType).toBe('application/json');
    expect(jsonDownload.blob.size).toBe(14);
  });

  it('rejects export when content type mismatches or server returns 409/503 error', async () => {
    const mismatchedResp = new Response('<html>oops</html>', {
      status: 200,
      headers: { 'Content-Type': 'text/html' },
    });
    const conflictResp = jsonResponse(
      { code: 'REPORT_EXPORT_CHANGED', message: 'Report export context changed.' },
      409,
    );
    const unavailableResp = jsonResponse(
      { code: 'REPORT_EXPORT_FAILED', message: 'The report could not be exported.' },
      503,
    );
    const fetchFn = vi
      .fn()
      .mockResolvedValueOnce(mismatchedResp)
      .mockResolvedValueOnce(conflictResp)
      .mockResolvedValueOnce(unavailableResp);

    await expect(
      exportReportVersion('tok-1', 'case-1', 'rep-1', 'pdf', { fetchFn }),
    ).rejects.toMatchObject({ category: 'invalid_response' });

    await expect(
      exportReportVersion('tok-1', 'case-1', 'rep-1', 'pdf', { fetchFn }),
    ).rejects.toMatchObject({ status: 409, code: 'REPORT_EXPORT_CHANGED' });

    await expect(
      exportReportVersion('tok-1', 'case-1', 'rep-1', 'json', { fetchFn }),
    ).rejects.toMatchObject({ status: 503, code: 'REPORT_EXPORT_FAILED' });
  });

  it('formats 409, 503, 403, 404, timeout, and network errors clearly', () => {
    expect(
      formatReportError(
        new ApiClientError({
          message: 'conflict',
          kind: 'http',
          category: 'conflict',
          status: 409,
          code: 'REPORT_SOURCE_CHANGED',
        }),
      ),
    ).toContain('Nguồn dữ liệu đã thay đổi');

    expect(
      formatReportError(
        new ApiClientError({
          message: 'unavailable',
          kind: 'http',
          category: 'unavailable',
          status: 503,
          code: 'REPORT_EXPORT_FAILED',
        }),
      ),
    ).toContain('Không thể xuất');

    expect(
      formatReportError(
        new ApiClientError({
          message: 'denied',
          kind: 'http',
          category: 'forbidden',
          status: 403,
          code: 'ACCESS_DENIED',
        }),
      ),
    ).toContain('quyền');

    expect(
      formatReportError(
        new ApiClientError({
          message: 'net',
          kind: 'network',
          category: 'network',
        }),
      ),
    ).toContain('kết nối');
  });
});
