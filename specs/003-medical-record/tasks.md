# Tasks — 003 Medical Record Management

**Đầu vào** — [Spec](spec.md), [Plan](plan.md), [Research](research.md), [Data model](data-model.md), [OpenAPI 0.3.0](contracts/medical-record.openapi.json), [Quickstart](quickstart.md). D1–D6 đã duyệt.

**Trạng thái** — Backend Core (`T001–T008`, `T011–T014`) và Backend bàn giao (`T015`, `T018–T022`) đã hoàn thành và kiểm chứng tại `codex/update` (`0bfaae61c5a7dcb8c8f65783aeba70bd1fb66da0`). **Backend Completion Gate đã mở** cho Frontend (`T009–T010`, `T016–T017`, `T023`). Hai agent làm việc tuần tự trên nhánh duy nhất `codex/update`. Mọi checkbox là bằng chứng hoàn thành. [P] chỉ áp dụng sau khi prerequisite của task đã xong và các task đồng thời không sửa chung file.

## Phase 1 — Setup

- [X] T001 **Codex** — Đối chiếu nhánh làm việc với baseline Feature 002 và bàn giao cùng một revision OpenAPI cho Antigravity tại `specs/003-medical-record/contracts/medical-record.openapi.json`. **Phụ thuộc** — D1–D6, baseline PR #16, giao task. **Nghiệm thu/kiểm tra** — Ghi SHA hoặc tree, xác nhận 12 operation và hai bên dùng cùng contract. Tách quyền bàn giao Git khỏi quyền merge.

## Phase 2 — Foundational

- [X] T002 [P] **Codex** — Thêm model và revision Alembic tại `backend/app/db/medical_record_models.py`, `backend/migrations/versions/0003_medical_record.py`. Theo [data-model.md](data-model.md#ca-bệnh-và-tài-liệu), triển khai `medical_cases.id`, `medical_cases.created_at`, `medical_cases.created_by_user_id`, `medical_cases.responsible_doctor_id`, `medical_case_members.case_id`, `medical_case_members.user_id`, `medical_case_members.granted_by_user_id`, `medical_case_members.granted_at`, `medical_documents.id`, `medical_documents.case_id`, `medical_documents.original_filename`, `medical_documents.size_bytes`, `medical_documents.page_count`, `medical_documents.content_sha256`, `medical_documents.uploaded_at`, `medical_extractions.document_id`, `medical_extractions.source`, `medical_extractions.status`, `medical_extractions.groups`, `medical_extractions.error_code`, `medical_extractions.updated_at`. **Phụ thuộc** — T001. **Nghiệm thu/kiểm tra** — UUID/FK/UNIQUE/CHECK/index, một Alembic head sau 0002, kiểm với T004. Dùng Base/metadata và lifecycle DB hiện có.
- [X] T003 [P] **Codex** — Tích hợp middleware và định nghĩa dịch vụ kiểm quyền tại `backend/app/core/auth_http.py`, `backend/app/modules/cases/authorization.py`. **Phụ thuộc** — T001. **Nghiệm thu/kiểm tra** — Dùng guard 002, D1–D6, CSRF trước mutation, lỗi chung, no-store, lọc theo ca và tái kiểm tra trong giao dịch. Kiểm unit chính sách với T004. Dùng giao diện truy vấn theo schema đã chốt; tránh sửa model và migration của T002.
- [X] T004 **Codex** — Chạy targeted tests tại `backend/tests/test_medical_record_schema.py`, `backend/tests/test_case_authorization.py`. **Phụ thuộc** — T002–T003. **Nghiệm thu/kiểm tra** — PostgreSQL thật, upgrade sạch/từ 0002, downgrade trên DB cô lập và upgrade lại. Kiểm tích hợp truy vấn quyền với model của T002, CHECK/FK/UNIQUE, current-role, phiên bị thu hồi, ADMIN và ca ngoài quyền. Chạy pytest hai file và Ruff phần sửa.

### Bằng chứng Batch 1 — 2026-12-05

- **T001** — Baseline tài liệu `683259794969b63b5da165c62cd7798ed26fbc39` đã có tại `origin/codex/update`. Backend, Frontend và workflow trên baseline khớp revision Feature 002 đã kiểm thử. OpenAPI 0.3.0 gồm 12 operation, Git blob `2000b0000ef381dce82ee0ee2ff48249420c0373`. Handoff T009 dùng revision này. Antigravity xác nhận đồng bộ và contract khi nhận task.
- **T002–T003** — Revision 0003 và bốn bảng đã kiểm trên PostgreSQL 17.9 cô lập. Guard quyền tái sử dụng 002, khóa ca và kiểm lại phạm vi trong transaction. Middleware 003 tái sử dụng no-store, lỗi an toàn và CSRF. Downgrade từ chối khi có audit 003 hoặc dữ liệu ca.
- **T004** — Từ `backend/`, chạy `python -m alembic upgrade head`, `python -m alembic downgrade 0002_auth_user_management`, rồi `python -m alembic upgrade head` và kiểm revision tại từng mốc. `python -m pytest -p no:cacheprovider -q tests/test_medical_record_schema.py tests/test_case_authorization.py tests/test_auth_schema.py tests/test_auth_http.py` trong venv dự án: 27 PASS gồm 8 test 003 và 19 regression 002. Ruff check và format check PASS trên sáu file Python sửa trong batch. Kết quả gắn với mã nguồn trong commit Batch 1 chứa bản ghi này.

## Phase 3 — US1 · Tạo và tra cứu ca (P1)

**Kiểm thử độc lập** — Đăng nhập với tài khoản tổng hợp, tạo ca bằng DOCTOR và STAFF, mở lại đúng chi tiết. Kiểm membership, bộ chọn và các request trực tiếp ngoài quyền.

- [X] T005 [P] [US1] **Codex** — Viết contract tests 8 operation US1 tại `backend/tests/test_medical_case_contract.py`. **Phụ thuộc** — T004. **Nghiệm thu/kiểm tra** — So OpenAPI với runtime sau T007, gồm schema response lỗi, header, cursor, request, status và no-store.
- [X] T006 [P] [US1] **Codex** — Xây dựng service tạo/list/detail, lookup, grant/revoke/list tại `backend/app/modules/cases/service.py`. **Phụ thuộc** — T004. **Nghiệm thu/kiểm tra** — Assignment và membership nguyên tử, phân trang sau lọc, hai bộ chọn gọn, kiểm đích lần cuối dưới khóa, revoke hiệu lực sau commit. Kiểm với T008.
- [X] T007 [US1] **Codex** — Kết nối case routes tại `backend/app/modules/cases/router.py`, `backend/app/main.py`. Tích hợp audit tại `backend/app/modules/audit/service.py`, `backend/app/db/auth_models.py` và cập nhật revision của T002 cùng enum tại `specs/002-authentication-user-management/contracts/authentication.openapi.json` khi triển khai. **Phụ thuộc** — T005–T006. **Nghiệm thu/kiểm tra** — Audit tạo/cấp/thu hồi ghi cùng transaction, tránh metadata y tế và audit lặp. Tương thích bộ lọc audit 002, chạy pytest targeted US1 và audit.
- [X] T008 [US1] **Codex** — Kiểm tích hợp tại `backend/tests/test_medical_cases.py`. **Phụ thuộc** — T007. **Nghiệm thu/kiểm tra** — Tạo DOCTOR/STAFF, lookup lọc đúng và phân trang, đích đổi trạng thái, ID chéo ca, audit rollback, grant/revoke lặp, khóa/mở khóa, đổi role và phiên mới. Chạy pytest ba file US1/foundation liên quan và regression audit 002 bị ảnh hưởng.
### Bằng chứng Batch 2 — 2026-12-05

- **T005–T006** — Kiểm contract/runtime cho tám operation Case Management. Phân trang sau lọc quyền, assignment và membership trong transaction, chỉ lộ metadata và các trường bộ chọn theo OpenAPI.
- **T007** — Case router dùng guard, CSRF và no-store của 002. Ba action audit đã có trong CHECK của migration 0003 và được đồng bộ với service, ORM và enum audit OpenAPI 002. OpenAPI 003 giữ 0.3.0, blob `2000b0000ef381dce82ee0ee2ff48249420c0373`. Antigravity đồng bộ kiểu và bộ lọc audit Frontend sau Backend Completion Gate.
- **T008** — PostgreSQL 17.9 cô lập, `python -m alembic upgrade head` PASS. Từ `backend/` trong venv, `python -m pytest -p no:cacheprovider -q tests/test_medical_case_contract.py tests/test_medical_cases.py tests/test_case_authorization.py tests/test_auth_http.py tests/test_auth_openapi.py tests/test_auth_audit.py tests/test_audit_service.py tests/test_auth_schema.py`: 75 PASS, gồm 13 case mới và 62 affected regression. Kiểm cả cấp/thu hồi đồng thời và rollback khi audit lỗi. Ruff check và format check PASS trên 10 file Python. Bằng chứng áp dụng cho mã trong commit Batch 2 chứa bản ghi này.

### Frontend US1 — Sau Backend Completion Gate

- [X] T009 [US1] **Antigravity** — Dựng client typed, fixtures và case routes tại `frontend/src/features/medical-record/apiClient.ts`, `frontend/src/features/medical-record/fixtures.ts` và route entry hiện có. **Phụ thuộc** — Backend Completion Gate và xác nhận handoff. **Nghiệm thu/kiểm tra** — Dùng auth 002, hợp đồng lỗi và kiểm typecheck, fixture bám JSON contract.
- [X] T010 [US1] **Antigravity** — Làm list/detail/create, bộ chọn và thành viên tại `frontend/src/features/medical-record/CaseListPage.tsx`, `frontend/src/features/medical-record/CaseDetailPage.tsx`, `frontend/src/features/medical-record/CaseMembers.tsx`. **Phụ thuộc** — T009. **Nghiệm thu/kiểm tra** — Dùng Design System, các trạng thái tải/trống/lỗi/404, can_manage_access, hai bộ chọn và refresh sau thay đổi. Chạy Vitest tại `frontend/src/features/medical-record/cases.test.tsx` và typecheck.

## Phase 4 — US2 · Tiếp nhận và đọc PDF (P1)

**Kiểm thử độc lập** — Dùng ca có sẵn, PDF tổng hợp đúng biên và tài khoản khác quyền. Sau khi upload thành công, mở lại và so byte đúng ca.

- [X] T011 [P] [US2] **Codex** — Viết contract tests upload/read tại `backend/tests/test_medical_document_contract.py`. **Phụ thuộc** — T008. **Nghiệm thu/kiểm tra** — Phủ byte, header, lỗi và 200 toàn phần khi Range, kiểm runtime sau T014.
- [X] T012 [P] [US2] **Codex** — Khóa pypdf sau kiểm giấy phép và tương thích. Làm parser, SHA-256, staging/publish và đối soát tại `backend/pyproject.toml`, `backend/uv.lock`, `backend/app/modules/documents/storage.py`, `backend/app/modules/documents/validation.py`. **Phụ thuộc** — T008, quyền thêm dependency và volume thử phù hợp. **Nghiệm thu/kiểm tra** — Biên byte và trang, định dạng thực, đọc sai từ chối, tên chỉ để hiển thị, không ghi đè, log đã lọc. Chạy unit storage/validation.
- [X] T013 [US2] **Codex** — Lưu metadata và phục vụ PDF riêng tư tại `backend/app/modules/documents/service.py`. **Phụ thuộc** — T012. **Nghiệm thu/kiểm tra** — Kiểm ca–PDF, serialized upload, rollback/đối soát commit, 409 giữ nguyên PDF, retry không làm lộ hồ sơ dở dang. Kiểm với T015.
- [X] T014 [US2] **Codex** — Kết nối upload/read và response metadata tại `backend/app/modules/documents/router.py`, `backend/app/main.py`, `backend/app/modules/cases/router.py`. **Phụ thuộc** — T011, T013. **Nghiệm thu/kiểm tra** — Guard trước body, private PDF bearer, no-store, nosniff, Range bỏ qua. Chạy T011.
### Bằng chứng Batch 3 — 2026-12-05

- **T011–T014** — Upload/GET nội dung theo OpenAPI 0.3.0, blob `2000b0000ef381dce82ee0ee2ff48249420c0373`. Kiểm quyền trước khi nhận body và kiểm lại dưới khóa ca. pypdf 7.2.0 được pin bằng uv. Storage đọc UUID và xác minh digest, publish hard link không ghi đè, rollback dọn file do lượt upload tạo. Nếu chưa biết kết quả commit, đối soát qua kết nối mới và giữ file khi DB chưa xác minh được.
- **Xác minh** — PostgreSQL 17.9 tổng hợp và thư mục tạm cô lập, Alembic `0003_medical_record`. Từ `backend/` trong venv, `python -m pytest -p no:cacheprovider -q tests/test_medical_document_contract.py tests/test_private_pdf_storage.py tests/test_medical_case_contract.py tests/test_auth_openapi.py`: 37 PASS, gồm 13 test Batch 3 và 24 hồi quy. Ruff check, Ruff format check và `uv lock --check` PASS. Bằng chứng gắn với mã trong commit Batch 3 chứa bản ghi này.
- **Handoff** — T015 kiểm tích hợp PDF trên revision Backend Core được bàn giao, sau đó T018 và T019 có thể tiến hành theo dependency. Dùng `documents.service.require_document(auth, case_id, document_id)` cho metadata nội bộ đã kiểm quyền và `read_document_bytes(storage, document)` để đọc đúng bytes. Luồng ghi extraction phải dùng khóa ca/tài liệu theo data model. Operator cấp `MEDICAL_RECORD_STORAGE_ROOT` theo Quickstart. Backend Completion Gate còn đóng cho đến khi T015 và T018–T022 đạt.

- [X] T015 [US2] **Antigravity** — Kiểm tích hợp tại `backend/tests/test_medical_documents.py`. **Phụ thuộc** — T014. **Nghiệm thu/kiểm tra** — PDF lỗi/biên, duplicate/race, lỗi file/DB/commit, truy cập ID chéo, thu hồi giữa upload và commit, PDF riêng tư. Chạy pytest module tài liệu và regression ca bị ảnh hưởng.
- [X] T016 [US2] **Antigravity** — Tích hợp upload dạng byte và xử lý phản hồi chưa rõ tại `frontend/src/features/medical-record/apiClient.ts`, `frontend/src/features/medical-record/DocumentUpload.tsx`, `frontend/src/features/medical-record/CaseDetailPage.tsx`. **Phụ thuộc** — T010. **Nghiệm thu/kiểm tra** — Trạng thái upload, thử lại và giữ hồ sơ khi 409, tải chi tiết trước khi gửi lại. Chạy Vitest tại `frontend/src/features/medical-record/upload.test.tsx`.
- [X] T017 [US2] **Antigravity** — Kiểm tương thích và khóa pdfjs-dist, dùng byte đã xác thực để tải, render, chuyển trang và hủy viewer tại `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/features/medical-record/PdfViewer.tsx`. **Phụ thuộc** — T016, quyền thêm dependency. **Nghiệm thu/kiểm tra** — Worker cùng origin, PDF text/ảnh, hết quyền hoặc chuyển ca dọn request và tài nguyên, thử lại render. Chạy build và Vitest viewer.

## Phase 5 — US3 · Mock Extraction và citation (P2)

**Kiểm thử độc lập** — Nạp ca có PDF tổng hợp khớp/không khớp fixture. Kiểm năm nhóm, nguồn đã đối chiếu và phục hồi sau lỗi Mock.

- [X] T018 [P] [US3] **Antigravity** — Viết contract tests extraction tại `backend/tests/test_medical_extraction_contract.py`. **Phụ thuộc** — T015. **Nghiệm thu/kiểm tra** — Hai operation, schema các trạng thái/lỗi, access và no-store. Kiểm runtime sau T021.
- [X] T019 [P] [US3] **Antigravity** — Tạo fixture tổng hợp và provider tại `backend/app/modules/extraction/fixtures/`, `backend/app/modules/extraction/provider.py` và mẫu lỗi riêng tại `backend/tests/fixtures/medical_record/`. **Phụ thuộc** — T015. **Nghiệm thu/kiểm tra** — Đối chiếu hash/byte và vùng nguồn, bao phủ năm nhóm với ít nhất một nhóm thiếu. Kiểm trùng tên/sửa byte và xác nhận nguồn fixture theo Constitution.
- [X] T020 [US3] **Antigravity** — Validate và lưu kết quả, phân xử retry tại `backend/app/modules/extraction/service.py`. Theo [data-model.md](data-model.md#provider-fixture-và-kết-quả) triển khai `medical_extractions.groups`, `ExtractedItem.value`, `ExtractedItem.citation`, `Citation.document_id`, `Citation.page`, `Citation.rect`, `Citation.source_text`, `SourceRect.left`, `SourceRect.top`, `SourceRect.right`, `SourceRect.bottom`. **Phụ thuộc** — T019. **Nghiệm thu/kiểm tra** — Kiểm đúng tài liệu/trang/vùng, phân biệt thiếu dữ liệu/no_fixture/failed, trạng thái terminal được tái sử dụng và retry không cần upload. Kiểm với T022.
- [X] T021 [US3] **Antigravity** — Kết nối GET/POST extraction tại `backend/app/modules/extraction/router.py`, `backend/app/main.py`. **Phụ thuộc** — T018, T020. **Nghiệm thu/kiểm tra** — Guard đúng ca/tài liệu và status theo OpenAPI. Chạy T018.
- [X] T022 [US3] **Antigravity** — Kiểm tích hợp tại `backend/tests/test_medical_extraction.py`. **Phụ thuộc** — T021. **Nghiệm thu/kiểm tra** — Dữ liệu tổng hợp, hash mismatch, no_fixture, lỗi tạm thời, citation sai, revoke trong luồng xử lý và không lộ dữ liệu. Chạy pytest extraction và affected document regression.

### Bằng chứng Batch 4 (Backend Gate) — 2026-12-05

- **T015, T018–T022** — Triển khai trên `codex/update`, commit `0bfaae61c5a7dcb8c8f65783aeba70bd1fb66da0` (tree `5fde73d5fbb326bd67ae8a46b962cf7d7cd5e60c`), giữ nguyên baseline Codex `dbfe07587df578fea04fd83c3667fd2d0c3bebfc` và OpenAPI 0.3.0 (`2000b0000ef381dce82ee0ee2ff48249420c0373`).
- **Xác minh**:
  - `python -m pytest -p no:cacheprovider -q tests/test_medical_documents.py tests/test_medical_document_contract.py tests/test_private_pdf_storage.py tests/test_medical_cases.py`: **24 PASS**.
  - `python -m pytest -p no:cacheprovider -q tests/test_medical_extraction_contract.py tests/test_medical_extraction.py`: **14 PASS**.
  - Gate regression (`test_auth_openapi.py`, `test_auth_http.py`, `test_medical_record_schema.py`, `test_case_authorization.py`, `test_medical_case_contract.py`, `test_medical_cases.py`, `test_medical_document_contract.py`, `test_private_pdf_storage.py`, `test_medical_documents.py`, `test_medical_extraction_contract.py`, `test_medical_extraction.py`): **87 PASS, 0 FAIL**.
  - `ruff check .`, `ruff format --check .` (83 files) và `uv lock --check`: **PASS**. Giới hạn Windows local: symlink thực tế tiếp tục kiểm trên Linux CI.
- **Backend Completion Gate** — **MỞ** tại `0bfaae61c5a7dcb8c8f65783aeba70bd1fb66da0`. Frontend (`T009–T010`, `T016–T017`, `T023`) đủ điều kiện triển khai trên `codex/update`.
- [X] T023 [US3] **Antigravity** — Làm panel năm nhóm và tương tác citation tại `frontend/src/features/medical-record/StructuredRecordPanel.tsx`, `frontend/src/features/medical-record/PdfViewer.tsx`, `frontend/src/features/medical-record/CaseDetailPage.tsx`. **Phụ thuộc** — T017. **Nghiệm thu/kiểm tra** — Nhãn Mock, hai cột desktop, layout hẹp, nhảy trang/đánh dấu theo crop/rotation/resize/zoom, đủ trạng thái và retry. Chạy Vitest tại `frontend/src/features/medical-record/citation.test.tsx`, lint/typecheck/build liên quan.

### Bằng chứng Batch 5 (Frontend US1–US3) — 2026-12-05

- **T009–T010, T016–T017, T023** — Triển khai trên `codex/update`, khóa `pdfjs-dist@6.5.438` cùng worker cục bộ Vite (`?url`), đồng bộ `AuditAction` 003 và routes `/medical-record/cases` + `/medical-record/cases/:caseId`.
- **Xác minh**:
  - `npm run typecheck`, `npm run lint`, `npm run build` (bundle `pdf.worker.min` cục bộ): **PASS** theo bàn giao Batch 5.
  - **Đính chính format** — Independent Review T025 ghi `npm run format:check` exit 1 ở `frontend/src/styles/tokens.css` khi kiểm baseline `6ad31ca847e542b83be4405ee8d8326e0fd954b8`. Sau chuẩn hóa working copy, Prettier PASS toàn Frontend tại T026 và khi xác minh lại độc lập. Hai commit giữ cùng blob CSS `071e1f4a6fbd820810d831fd38af67c5b7e31294`.
  - `npm run test` (`vitest run`): **8 files / 67 tests PASS** (gồm `cases.test.tsx`, `upload.test.tsx`, `citation.test.tsx` và regression 001/002).
  - Kiểm chứng real-stack Chromium trên FastAPI (`127.0.0.1:8000`) + PostgreSQL + Vite (`127.0.0.1:5173`): xác nhận đăng nhập, tạo ca, upload & render `synthetic_case_primary.pdf` (trang 1, trang 2, zoom 130%, resize 900px) và `synthetic_case_rotated_crop.pdf` (`Rotate=90` + `CropBox`) với highlight bao đúng văn bản nguồn. Sẵn sàng cho T024 E2E.

## Phase 6 — Integration, review và nghiệm thu

- [X] T024 **Antigravity** — Chạy E2E trên stack thật tại `frontend/e2e/medical-record.spec.ts`. **Phụ thuộc** — T008, T015–T017, T022–T023 và revision tích hợp chung. **Nghiệm thu/kiểm tra** — Login đến citation, quyền và thu hồi, no_fixture, lỗi/phục hồi và hiển thị viewer. Chạy Playwright theo tag medical record và ghi SHA/tree.

### Bằng chứng Batch 6 (T024 E2E) — 2026-12-05

- **T024** — `frontend/e2e/medical-record.spec.ts` (đăng ký trong `chromium` project tại `frontend/playwright.config.ts`). Chạy `npx playwright test --no-deps --grep "medical record" --trace off` trên PostgreSQL 17.9 + FastAPI + Vite + Chromium thật: **1 passed (38.4s)**. Phủ `ADMIN` denial, tạo ca `DOCTOR`/`STAFF`, upload & private storage check, `synthetic_case_primary.pdf` (5 nhóm, trang 1/2, zoom 130%, resize 900px), cấp/thu hồi membership & `404` sau thu hồi, `synthetic_case_rotated_crop.pdf` (`Rotate=90` + `CropBox`), chuyển ca không giữ highlight cũ, và PDF ngoài fixture (`no_fixture`). Sẵn sàng cho T025 Independent Review.
- [X] T025 **Independent Reviewer** — Rà độc lập contract, truy cập, lifecycle, storage, trích dẫn và bằng chứng tại `specs/003-medical-record/quickstart.md`. **Phụ thuộc** — T024. **Nghiệm thu/kiểm tra** — Rà security và FR/SC, giữ verdict và finding theo SHA. Reviewer kiểm lại nhóm sửa có ảnh hưởng. *(Verdict tại `6ad31ca847e542b83be4405ee8d8326e0fd954b8`: **CONDITIONAL GO — REMEDIATION REQUIRED** với F-001, F-002, F-003; chờ scoped re-verification sau T026).*
- [X] T026 **Codex và Antigravity** — Sửa finding theo phạm vi tác giả tại `backend/app/modules/`, `frontend/src/features/medical-record/`. **Phụ thuộc** — T025. **Nghiệm thu/kiểm tra** — Mỗi agent sửa phần mình, chạy failed tests và affected regression, bàn giao cho Reviewer xác minh độc lập. Ghi không có remediation nếu review không có finding cần sửa.

### Bằng chứng Batch 7 (T026 Scoped Remediation — Antigravity) — 2026-12-05

- **F-001 (MEDIUM — Remediated)**: `frontend/src/features/medical-record/CaseDetailPage.tsx` đồng bộ `pageState` theo `caseId`, reset `currentPage = 1` và `activeCitation = null` khi `caseId` thay đổi hoặc tải lại chi tiết, kèm key cô lập cho `PdfViewer` và `StructuredRecordPanel`. Regression test tại `frontend/src/features/medical-record/citation.test.tsx` (3/3 PASS) xác minh chuyển trực tiếp từ ca 2 trang (trang 2) sang ca 1 trang không gọi `getPage(2)` và không phát sinh `renderError`.
- **F-002 (MEDIUM — Remediated)**: Chạy `npx prettier --write src/styles/tokens.css` (chỉ chuẩn hóa line ending/formatting, không đổi tên/giá trị token). `npm run format:check`, `npm run typecheck`, `npm run lint`, `npm run build` đều **PASS**.
- **F-003 (HIGH — OPEN)**: `.github/workflows/foundation.yml` job `e2e` chưa cấp `MEDICAL_RECORD_STORAGE_ROOT`; giữ OPEN và bàn giao Codex xử lý tại T027 (tạo thư mục tạm `chmod 700` ngoài webroot, cleanup sau test và xác minh real-stack E2E + POSIX symlink trên Linux CI).
- **Independent re-verification** — Kiểm `94ef3030f234a4a3723fa8a0d22503133ea77955`, tree `31102e960e3230bbceb933fc814c83a6f9cc0fb1`. F-001 đã sửa lỗi trang 2 → PDF một trang, Vitest 3/3 PASS. Chạy regression mới với component baseline tái hiện trang 2/1 và lỗi render. F-002 CLOSED, Prettier PASS và blob CSS giống nhau. F-003 vẫn OPEN tại T027.
- **F-004 (MEDIUM — OPEN)** — Phép thử có callback upload trả muộn tái hiện metadata ca A được đưa vào viewer của ca B. `handleUploaded` cập nhật `prev.document` mà chưa đối chiếu ca hiện tại và `doc.case_id`. Ràng buộc callback upload, refresh và mất quyền vào ca còn hoạt động và bổ sung regression chuyển ca khi upload đang chờ. **CONDITIONAL GO — ADDITIONAL REMEDIATION REQUIRED**. Giữ T026 mở và chưa chuyển sang T027.
- **F-004 (MEDIUM — Remediated, Independent verification pending)**:
  - **Root cause & fix**: `CaseDetailPage.tsx` bổ sung `activeCaseIdRef` theo dõi `caseId` hiện hành; `handleUploaded` kiểm tra `doc.case_id === activeCaseIdRef.current` và `prev.id === doc.case_id`; `clearClinicalState` (`handleCaseLostAccess`) và `fetchCaseDetail` (`handleRefreshCase`) ràng buộc `expectedCaseId`/`sourceCaseId` với `activeCaseIdRef.current` và dùng `useCallback` ổn định theo `caseId`; `DocumentUpload.tsx` bổ sung `mountedRef` + `activeCaseIdRef` chặn callback sau unmount hoặc đổi ca.
  - **Callbacks cùng nguyên nhân đã kiểm tra**: `fetchCaseDetail`, `DocumentUpload` (`onUploaded`, `onRefreshCase`, `onCaseLostAccess`), `CaseMembers` (`onCaseLostAccess` + `key` theo ca), `PdfViewer` (`AbortController` + `cancelled` + `onCaseLostAccess`), `StructuredRecordPanel` (`AbortController` + `onCaseLostAccess`).
  - **Regression & Verification**: `npx vitest run src/features/medical-record/citation.test.tsx src/features/medical-record/upload.test.tsx src/features/medical-record/cases.test.tsx` (**3 files / 10 tests PASS**, gồm test F-004 deferred upload khi chuyển ca và test unmount `DocumentUpload`), `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm run build` đều **PASS**. Chờ scoped Independent Verification đối với F-004.
- **Scoped Independent Re-verification (F-004)** — Kiểm `eef6caae002c23caa6fb47800010597a39c34174` (tree `f6712af3de1a4553f00d0a2b8f5d6cd9240719a5`), diff `94ef303..eef6caa` (5 files) và OpenAPI blob `2000b0000ef381dce82ee0ee2ff48249420c0373` không đổi. Xác nhận `CaseDetailPage.tsx` và `DocumentUpload.tsx` chặn stale upload/refresh/lost-access callbacks, an toàn với unmount, A → B → A và StrictMode, giữ memoized callbacks ổn định và key không trùng. Targeted Vitest `citation.test.tsx`, `upload.test.tsx`, `cases.test.tsx`: **3 files / 10 tests PASS**. **F-001 CLOSED, F-002 CLOSED, F-004 CLOSED**. Chỉ còn **F-003 (HIGH — OPEN)** thuộc T027 (`MEDICAL_RECORD_STORAGE_ROOT` trong `.github/workflows/foundation.yml`). **Verdict: GO FOR T027 — F-004 CLOSED, ONLY F-003 PENDING**. T026 giữ mở đến khi F-003 được xử lý tại T027.
- **T027 chuẩn bị CI** — Cấu hình private storage E2E riêng tại RUNNER_TEMP, xác minh quyền 700 và hard link trước khi khởi động Backend, xoá sau khi dừng Backend. Backend CI yêu cầu test symlink thật trên Linux. F-003, T026 và T027 chờ bằng chứng workflow thực tế. T028 chờ người dùng.
- [X] T027 **Codex** — Hoàn thiện required CI và chạy full regression cuối tại `.github/workflows/foundation.yml`. **Phụ thuộc** — T026, verdict review phù hợp và quyền chạy CI từ người dùng khi cần. **Nghiệm thu/kiểm tra** — Backend, Frontend, Playwright, lint/typecheck/build, audit/no-secret checks. Ghi run và SHA/tree duy nhất của revision nghiệm thu.
### Bằng chứng Required CI T027 — 2026-12-05

- [PR #20](https://github.com/duy-301205/telemedicine-ai-assistant/pull/20), [Full-stack CI 47535523662](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47535523662). PR head `d9c914f4b44cf67f6d6dac146cfc5609500ea194`, checkout SHA `bf1850d1c4112147b8378d1578bc004d7210b5c6`, Git tree chung `7201474c40ada4d6d204ccdb95bca75bfcb3cbf3`. Ba job đều ghi cùng revision. OpenAPI 0.3.0 blob `2000b0000ef381dce82ee0ee2ff48249420c0373`.
- Backend 603 PASS, Frontend 70 PASS, Playwright 11 PASS (10 khi Backend chạy, 1 kiểm readiness khi Backend dừng), 0 fail/skip mỗi suite. Lockfile, PostgreSQL 17.9, migration, Ruff, ESLint, Prettier, typecheck và production build PASS. Bước symlink Linux riêng PASS, yêu cầu symlink OS thật và test thất bại nếu tạo symlink trên POSIX không thành công.
- F-003 CLOSED. E2E thành công với private storage được tạo tại RUNNER_TEMP, quyền 700, kiểm hard link trước Bootstrap/Backend và cleanup sau khi dừng Backend. F-001, F-002 và F-004 đã được Reviewer đóng; phạm vi sửa sau review là CI, test và tài liệu. Lượt CI đầu 47535277713 dừng Backend tại Ruff do import thừa, import order và formatting trong test tài liệu. Đã sửa không đổi assertion, dùng số liệu chỉ từ lượt CI cuối.
- T025–T027 hoàn thành. T028 là quyết định nghiệm thu của người dùng theo [Quickstart](quickstart.md#t028--user-acceptance). Bằng chứng là Web/Mock, chưa đo KPI MT1 hoặc đánh giá lâm sàng.

- [X] T028 **Người dùng** — Nghiệm thu và checkpoint PR với bằng chứng chuẩn bị bởi Codex tại `specs/003-medical-record/quickstart.md`, `specs/003-medical-record/tasks.md`. **Phụ thuộc** — T027. **Nghiệm thu/kiểm tra** — Đối chiếu từng SC và revision CI, ghi phê duyệt riêng với quyết định merge, ghi SHA merge sau khi có xác nhận. Bằng chứng Web/Mock không dùng làm kết quả đo MT1.

### Xác nhận T028 — 2026-12-06

- Người dùng xác nhận nghiệm thu Feature 003 trên revision 986d5fa. Revision đầy đủ là 986d5fa5badb6eaf846ba6cfe6c9f6ebcba397c1, tree f381e5ecb511dd72f8879bea318e2bd90dea4d7b.
- [Required CI 47543077286](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47543077286) thành công ở Backend, Frontend và Playwright E2E trên head này.
- [PR #20](https://github.com/duy-301205/telemedicine-ai-assistant/pull/20) đã merge tại afbf7d051ef18b3d291a13be3438f22043b86a23. [PR #21](https://github.com/duy-301205/telemedicine-ai-assistant/pull/21) đã merge revision UI cuối tại e081b45fe4069a709d1d5e3d17f6fd1e5520b15e trên main, cùng Git tree với revision nghiệm thu.
- Feature 003 COMPLETE với phạm vi Web + Mock AI. KPI MT1 chưa được đo.

### Bằng chứng UI/UX Refinement trước T028 — 2026-12-05

- **Phạm vi được duyệt**: Tối ưu Application Layout, Sidebar theo vai trò (`ADMIN`, `DOCTOR`, `STAFF`), Header + Account Dropdown, Account Settings (2 tab Thông tin cá nhân / Bảo mật), Role-based Dashboard, System Health (`/admin/system-health`), `CaseListPage` + `CreateCaseDialog`, và `CaseDetailPage` Case-centric Workspace (3 tab `Hồ sơ bệnh án` / `Tổng quan ca` / `Thành viên & Quyền`). Không thay đổi Backend, Database, Migration, OpenAPI (`2000b0000ef381dce82ee0ee2ff48249420c0373`), D1–D6, Private Storage hoặc Mock Provider.
- **Bảo toàn lịch sử**: Bằng chứng CI run `47535523662` (Backend 603 PASS, Frontend 70 PASS, E2E 11 PASS) và Independent Review F-001–F-004 CLOSED là baseline tham chiếu trước refinement, **không** dùng làm bằng chứng CI cho mã nguồn UI mới.
- **Kiểm thử UI mới**: `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm run build`, `npm run test` (**9 files / 73 tests PASS**), `e2e/readiness.spec.ts` (2 PASS / 1 skip backend-down), và kiểm tra visual + responsive (1920/1440/1280/768/390px) trên stack cô lập (FastAPI + PostgreSQL 17.9 + Vite preview + Chromium).
- **Điều kiện trước khi đóng T028**: Chạy Required CI mới trên revision UI cuối cùng (bao gồm full Playwright E2E đã cập nhật) và giữ T028 ở trạng thái chờ người dùng nghiệm thu.

## Dependencies & Execution Order

| Batch | Task | Phụ thuộc thực thi |
| --- | --- | --- |
| 1 · Backend Foundation | T001–T004 | Contract và baseline đã chốt. Sau T001, T002 và T003 có phần triển khai độc lập. |
| 2 · Case & Access API | T005–T008 | T004. |
| 3 · PDF & Storage Backend | T011–T014 | Codex. T008, duyệt dependency và volume thử khi cần. |
| 4 · Backend bàn giao | T015, T018–T022 | Antigravity. Nhận revision đã kiểm chứng chứa T001–T014 thuộc Backend. T015 xác minh tích hợp PDF trước nhóm Extraction. |
| 5 · Case & Upload Frontend | T009–T010, T016 | Sau Backend Completion Gate, Antigravity dùng cùng contract. |
| 6 · PDF Viewer & Panel Frontend | T017, T023 | T016, dependency PDF.js đã duyệt. |
| 7 · Integration & Acceptance | T024–T028 | T023 và revision tích hợp chung. |

**Backend Completion Gate** — T001–T008, T011–T015 và T018–T022 đã hoàn thành, bằng chứng targeted đạt và Antigravity nhận đúng SHA/tree cùng contract. Sau gate mới bắt đầu T009 và các task Frontend. Gate là checkpoint điều phối.

- **US1** — T005 và T006 song song trên file riêng. T009 chờ gate.
- **US2** — T011 và T012 độc lập. T015 nhận handoff Backend sau T014.
- **US3** — T018 và T019 độc lập sau T015. T023 bắt đầu sau T017.
- Codex giữ trách nhiệm thiết kế Backend, database, authorization, contract, CI và trạng thái Tasks. Antigravity triển khai T015, T018–T022 theo contract đã chốt, sau đó thực hiện Frontend. Hai bên bàn giao theo SHA/tree và tránh sửa chung entrypoint hay contract cùng lúc. Merge do người dùng duyệt và thực hiện.

## Traceability và chiến lược nghiệm thu

| Nhóm | FR | SC | Task bằng chứng |
| --- | --- | --- | --- |
| US1 · Ca, assignment, quyền và lookup | FR-001, FR-004, FR-010 | SC-001, SC-003, SC-006 | T004–T010, T024 |
| US2 · Nhận và đọc hồ sơ riêng tư | FR-002, FR-003, FR-004, FR-005, FR-010, FR-011 | SC-002, SC-003, SC-006, SC-007 | T011–T017, T024 |
| US3 · Mock và nguồn | FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-010, FR-011 | SC-003, SC-004, SC-005, SC-006, SC-007 | T018–T024 |
| Review và nghiệm thu | FR-001–FR-011 | SC-001–SC-007 | T025–T028 |

MVP đầu tiên là US1. Sau đó bàn giao US2 và US3 dưới dạng các increment kiểm thử được bằng dữ liệu tổng hợp. Tổ chức lượt triển khai theo nhóm task đã được giao, thường 2–4 task liên quan. Chạy targeted tests sau từng chức năng hoặc module. Khi lỗi, sửa nguyên nhân rồi chạy lại test lỗi và hồi quy có ảnh hưởng. Full regression tại nghiệm thu và CI bắt buộc. Giữ nguyên assertion và gắn bằng chứng cuối với cùng SHA hoặc Git tree.


## Dashboard theo vai trò · 2026-12-12

- [X] T029 [US-Dashboard] Codex · Đã kiểm thử cục bộ · AC1–AC2. Cập nhật contracts/medical-record.openapi.json, backend/app/core/auth_openapi.py và backend/app/modules/cases/{router,service}.py.
- [X] T030 [US-Dashboard] Codex · Đã kiểm thử cục bộ · AC1–AC2. Kiểm tra contract, phân quyền, ca rỗng, trạng thái và phân trang trong backend/tests/test_medical_case_contract.py, test_medical_cases.py, test_medical_extraction_contract.py và test_consultation_lifecycle.py. Chạy pytest và Ruff.

Bằng chứng T029–T030 (2026-12-12, working tree). Từ backend, PostgreSQL 18 tạm, Zoom mock, `python -m pytest -q --tb=short tests/test_medical_cases.py tests/test_consultation_lifecycle.py tests/test_medical_case_contract.py tests/test_medical_document_contract.py tests/test_medical_extraction_contract.py tests/test_auth_openapi.py` đạt 44/44, một cảnh báo deprecation Starlette/AnyIO. `ruff check` và `ruff format --check` đạt trên 7 file Python thay đổi. Contract 0.4.0 cần schema 003–006. Chờ Antigravity tích hợp Dashboard, review và CI.
