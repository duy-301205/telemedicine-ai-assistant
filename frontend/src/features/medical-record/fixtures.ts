import type {
  AccountOption,
  CaseDetail,
  CaseMember,
  CaseSummary,
  DocumentMetadata,
  ExtractionFailed,
  ExtractionNoFixture,
  ExtractionNotStarted,
  ExtractionSuccess,
} from './apiClient';

export const FIXTURE_CASE_ID = '11111111-1111-4111-8111-111111111111';
export const FIXTURE_CASE_ID_2 = '22222222-2222-4222-8222-222222222222';
export const FIXTURE_DOC_ID = '33333333-3333-4333-8333-333333333333';

export const FIXTURE_CASES: CaseSummary[] = [
  { id: FIXTURE_CASE_ID, created_at: '2026-12-05T08:00:00Z' },
  { id: FIXTURE_CASE_ID_2, created_at: '2026-12-05T07:30:00Z' },
];

export const FIXTURE_DOCUMENT: DocumentMetadata = {
  id: FIXTURE_DOC_ID,
  case_id: FIXTURE_CASE_ID,
  original_filename: 'synthetic_case_primary.pdf',
  size_bytes: 1296,
  page_count: 2,
  uploaded_at: '2026-12-05T08:05:00Z',
};

export const FIXTURE_CASE_DETAIL_EMPTY: CaseDetail = {
  id: FIXTURE_CASE_ID,
  created_at: '2026-12-05T08:00:00Z',
  document: null,
  can_manage_access: true,
};

export const FIXTURE_CASE_DETAIL_WITH_DOC: CaseDetail = {
  id: FIXTURE_CASE_ID,
  created_at: '2026-12-05T08:00:00Z',
  document: FIXTURE_DOCUMENT,
  can_manage_access: true,
};

export const FIXTURE_DOCTORS: AccountOption[] = [
  { id: 'aaaa1111-1111-4111-8111-111111111111', display_name: 'BS. Nguyễn Văn A', role: 'DOCTOR' },
];

export const FIXTURE_MEMBER_CANDIDATES: AccountOption[] = [
  { id: 'bbbb2222-2222-4222-8222-222222222222', display_name: 'ĐD. Trần Thị B', role: 'STAFF' },
  { id: 'cccc3333-3333-4333-8333-333333333333', display_name: 'BS. Lê Văn C', role: 'DOCTOR' },
];

export const FIXTURE_MEMBERS: CaseMember[] = [
  { user_id: 'bbbb2222-2222-4222-8222-222222222222', granted_at: '2026-12-05T08:02:00Z' },
];

export const FIXTURE_EXTRACTION_NOT_STARTED: ExtractionNotStarted = {
  document_id: FIXTURE_DOC_ID,
  source: 'mock',
  status: 'not_started',
};

export const FIXTURE_EXTRACTION_SUCCESS: ExtractionSuccess = {
  document_id: FIXTURE_DOC_ID,
  source: 'mock',
  status: 'succeeded',
  groups: {
    symptoms: [
      {
        value: 'Ho khan kéo dài 5 ngày',
        citation: {
          document_id: FIXTURE_DOC_ID,
          page: 1,
          rect: { left: 0.0967, top: 0.1325, right: 0.6, bottom: 0.155 },
          source_text: 'Trieu chung: Ho khan keo dai 5 ngay',
        },
      },
    ],
    medical_history: [
      {
        value: 'Tăng huyết áp điều trị ổn định',
        citation: {
          document_id: FIXTURE_DOC_ID,
          page: 1,
          rect: { left: 0.0967, top: 0.2075, right: 0.6333, bottom: 0.23 },
          source_text: 'Tien su: Tang huyet ap dieu tri on dinh',
        },
      },
    ],
    medications: [
      {
        value: 'Paracetamol 500mg khi sốt',
        citation: {
          document_id: FIXTURE_DOC_ID,
          page: 2,
          rect: { left: 0.0967, top: 0.0825, right: 0.5667, bottom: 0.105 },
          source_text: 'Thuoc: Paracetamol 500mg khi sot',
        },
      },
    ],
    allergies: [],
    test_times: [
      {
        value: 'Công thức máu ngày 2026-12-01',
        citation: {
          document_id: FIXTURE_DOC_ID,
          page: 2,
          rect: { left: 0.0967, top: 0.1575, right: 0.7333, bottom: 0.18 },
          source_text: 'Thoi diem xet nghiem: Cong thuc mau ngay 2026-12-01',
        },
      },
    ],
  },
};

export const FIXTURE_EXTRACTION_NO_FIXTURE: ExtractionNoFixture = {
  document_id: FIXTURE_DOC_ID,
  source: 'mock',
  status: 'no_fixture',
  groups: {
    symptoms: [],
    medical_history: [],
    medications: [],
    allergies: [],
    test_times: [],
  },
};

export const FIXTURE_EXTRACTION_FAILED: ExtractionFailed = {
  document_id: FIXTURE_DOC_ID,
  source: 'mock',
  status: 'failed',
  error: {
    code: 'EXTRACTION_UNAVAILABLE',
    retryable: true,
  },
};
