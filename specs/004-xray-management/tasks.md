# Tasks — 004 X-ray Management

**Nhánh** — codex/update, một working tree dùng chung.
**Đầu vào** — [spec](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [OpenAPI](contracts/xray-management.openapi.json), [quickstart](quickstart.md), [requirements checklist](checklists/requirements.md).
**Trạng thái** — Checklist chưa thực hiện. Chỉ triển khai ID được giao và được đánh dấu Ready sau khi đủ dependency.
**Bằng chứng mỗi task** — Ghi revision, lệnh/ca thử, kết quả, file thay đổi và blocker tại checkpoint trong tasks.md. Không tick trước khi đủ bằng chứng. [P] chỉ là khả năng tách việc sau khi dependencies đạt, mọi thao tác trên working tree dùng chung cần bàn giao tuần tự.

## Phase 1 — Setup và Phase A Backend Foundation

- [X] T001 **Codex** — Chốt đường dẫn module, dependency Pillow/uv lock, cấu hình X_RAY_STORAGE_ROOT và giới hạn của Plan trong backend/pyproject.toml, backend/uv.lock, backend/app/modules/xray/config.py. **Phụ thuộc** — Feature 003 COMPLETE và plan được duyệt. **Kiểm thử/bằng chứng** — uv sync --locked, smoke import Pillow/Python 3.12, bảng fixture cấu hình hợp lệ/lỗi và root riêng; NFR-002, R3/R8.

## Phase 2 — Foundational và Phase A Backend Foundation

- [X] T002 [P] **Codex** — Tạo ORM và migration 0004 sau 0003, giữ dữ liệu cũ và chặn downgrade khi còn ảnh/analysis/audit X-ray, trong backend/app/db/xray_models.py, backend/app/db/auth_models.py, backend/migrations/env.py và backend/migrations/versions/0004_xray_management.py. Thi hành [data-model.md](data-model.md#ảnh-hiện-hành) cho xray_images.id, xray_images.case_id, xray_images.uploaded_by, xray_images.uploaded_at, xray_images.pa_confirmed, xray_images.source_media_type, xray_images.source_size_bytes, xray_images.source_sha256, xray_images.source_orientation, xray_images.width, xray_images.height, xray_images.stored_size_bytes, xray_images.stored_sha256; [data-model.md](data-model.md#phân-tích-hiện-hành) cho xray_analyses.image_id, xray_analyses.status, xray_analyses.attempt_id, xray_analyses.started_at, xray_analyses.finished_at, xray_analyses.provider_id, xray_analyses.provider_version, xray_analyses.predictions, xray_analyses.error_code, xray_analyses.retryable; [data-model.md](data-model.md#audit) cho audit_logs.action, audit_logs.case_id, audit_logs.xray_image_id, audit_logs.previous_xray_image_id. **Phụ thuộc** — T001. **Kiểm thử/bằng chứng** — PostgreSQL cô lập: upgrade/current, downgrade trống và downgrade có dữ liệu bị chặn, FK/unique/lifecycle CHECK và không đổi 002/003, tại backend/tests/test_xray_models.py; FR-004/006/007/009, SC-001/003.
- [X] T003 [P] **Codex** — Tạo schema wire, bản đồ lỗi và chuẩn hóa chính sách auth/headers theo contract X-ray trong backend/app/modules/xray/schemas.py và backend/app/modules/xray/authorization.py. Dùng guard 002 và helper khóa/visibility 003, thống nhất điều kiện no-store, nosniff cho byte và 404 xuyên ca. **Phụ thuộc** — T001. **Kiểm thử/bằng chứng** — Unit schema/guard và đối chiếu sáu operation, DTO 003 giữ nguyên; FR-001/004, NFR-001, SC-002.

### Checkpoint Batch 1 — T001–T003

- **T001 PASS** — Pillow 13.0.0 trong backend/pyproject.toml và backend/uv.lock. Python 3.12.16 import, encode và decode PNG tổng hợp thành công. uv sync --locked và uv lock --check PASS. backend/app/modules/xray/config.py cung cấp X_RAY_STORAGE_ROOT riêng và giới hạn từ Plan.
- **T002 PASS** — backend/app/db/xray_models.py, backend/app/db/auth_models.py và backend/migrations/versions/0004_xray_management.py. PostgreSQL 17.9 cô lập chạy Alembic upgrade 0003, upgrade head, downgrade 0003, upgrade lại head. Test kiểm FK/unique/payload, giữ dữ liệu baseline và chặn downgrade khi có ảnh, phân tích hoặc audit X-ray. Alembic env hiện có tự nhận revision.
- **T003 PASS** — backend/app/modules/xray/schemas.py, backend/app/modules/xray/authorization.py và backend/app/core/auth_http.py. Kiểm shape wire và error map của sáu operation, ADMIN và cross-case bị chặn, guard ghi dùng phiên thật và từ chối image ID cũ hoặc membership đã thu hồi. OpenAPI blob trước/sau là fd09986df704f5821689adc5579c3a1467ee492d. Runtime endpoint parity thuộc các task router sau.
- **Targeted regression PASS** — uv run --locked pytest -q tests/test_xray_foundation.py tests/test_xray_models.py tests/test_auth_schema.py tests/test_medical_record_schema.py tests/test_case_authorization.py tests/test_auth_http.py tests/test_audit_service.py tests/test_auth_audit.py tests/test_medical_document_contract.py tests/test_medical_extraction_contract.py. 85 PASS, 0 FAIL, 0 SKIP; 2 warnings từ pytest fixture rewrite và Starlette TestClient. Scoped Ruff check/format PASS. Baseline triển khai e7abeac, bằng chứng thuộc bộ thay đổi Batch 1 của commit này.
- **Bàn giao** — T004–T006 đã đủ dependency khi được giao. T007 chờ T004–T006, T008 chờ T007. Enforcement staging/decode, storage, router và recovery nằm ở các batch sau. Gate T014 chưa mở.

## Phase 3 — US1 (P1), Phase B Image Management

MVP chức năng là upload, replace trước phân tích và xem ảnh riêng tư. Có thể kiểm thử Backend qua API trên ca trống. UI của MVP được nghiệm thu sau Backend Gate.

- [ ] T004 [P] [US1] **Codex** — Viết contract/integration cases cho getCurrentXrayImage, uploadXrayImage, replaceCurrentXrayImage và readXrayImageContent trong backend/tests/test_xray_images_api.py. **Phụ thuộc** — T002–T003. **Kiểm thử/bằng chứng** — Red có chủ đích cho contract, ma trận D1–D6, ID sai ca/cũ, PA, lỗi HTTP, rollback và concurrent upload/replace/read. Green tại T008; FR-001–007, NFR-001/002, SC-001/002, R4/R7.
- [ ] T005 [P] [US1] **Codex** — Kiểm body raw sớm và khi stream, sniff/decode PNG/JPEG, giới hạn decoder và worker, normalize orientation, strip metadata và tạo hai hash trong backend/app/modules/xray/validation.py. **Phụ thuộc** — T002–T003. **Kiểm thử/bằng chứng** — backend/tests/test_xray_validation.py có ngưỡng byte/cạnh/tổng pixel, không có Content-Length, truncated/APNG/bomb, EXIF mirror và xoay, grayscale 16-bit, output 80 MiB độc lập, hai lượt biên cùng lúc, giới hạn staging, memory/encoding lỗi và dọn stage; FR-002–004, NFR-002, SC-001, R2/R3/R7.
- [ ] T006 [P] [US1] **Codex** — Lưu riêng X-ray, reuse primitive PDF, hard-link publication, bảo vệ root/link và recovery theo DB trong backend/app/modules/xray/storage.py và backend/app/modules/documents/storage.py. **Phụ thuộc** — T002–T003. **Kiểm thử/bằng chứng** — backend/tests/test_xray_storage.py kiểm dung lượng và digest PNG, chống traversal/symlink/reparse, no-overwrite, fsync lỗi, rollback, commit mơ hồ, orphan và PDF storage regression; FR-005/006, NFR-001, SC-001/002, R2/R4/R8.
- [ ] T007 [US1] **Codex** — Nối metadata, upload, replace, read bytes và audit qua router/service trong backend/app/modules/xray/images.py, backend/app/modules/xray/router.py, backend/app/modules/audit/service.py và backend/app/main.py. Tái kiểm quyền và slot/ID dưới khóa ca, bảo toàn ảnh cũ khi lỗi và vô hiệu ID cũ khi commit. Thi hành [data-model.md](data-model.md#audit) cho audit_logs.actor_user_id, audit_logs.occurred_at, audit_logs.action, audit_logs.outcome, audit_logs.case_id, audit_logs.xray_image_id và audit_logs.previous_xray_image_id. **Phụ thuộc** — T004–T006. **Kiểm thử/bằng chứng** — Targeted API/contract, upload đúp và replace tường minh, audit sạch, no-store/nosniff; FR-001–007, NFR-001/002, SC-001/002.
- [ ] T008 [US1] **Codex** — Hoàn tất kiểm tích hợp API ảnh trên PostgreSQL trong backend/tests/test_xray_images_api.py. **Phụ thuộc** — T007. **Kiểm thử/bằng chứng** — Hai upload/replace cạnh tranh, đọc đang replace, DB commit fail/unknown, cleanup lỗi sau commit vẫn trả thành công, thu hồi quyền trước ghi, ảnh hiện hành duy nhất, audit không chứa dữ liệu cấm, regression PDF ảnh hưởng; SC-001/002, R4/R7.

## Phase 4 — US2 (P2), Phase C Mock Analysis và Backend Completion Gate

Kiểm độc lập qua API với ảnh đã lưu gồm fixture khớp, ảnh ngoài fixture và fault Runtime. US2 cần API ảnh US1, không phụ thuộc UI.

- [ ] T009 [P] [US2] **Antigravity** — Viết contract cases cho readXrayAnalysis và processXrayAnalysis trong backend/tests/test_xray_analysis_api.py. **Phụ thuộc** — T002–T003. **Kiểm thử/bằng chứng** — Red có chủ đích với năm trạng thái, run/retry, kết quả dùng lại, stale ID, quyền, no_fixture, lỗi có/không retry, ambiguous 503; green tại T013; FR-001/008–010, SC-002/003.
- [ ] T010 [P] [US2] **Antigravity** — Tạo provider, catalog tổng hợp tái lập và validation đầu ra tại backend/app/modules/xray/provider.py, backend/app/modules/xray/fixtures/ và backend/tests/test_xray_provider.py. Thi hành [data-model.md](data-model.md#phân-tích-hiện-hành) cho xray_analyses.provider_id, xray_analyses.provider_version, xray_analyses.predictions và các phần tử nhãn/score/ROI. **Phụ thuộc** — T002–T003 và chốt giao diện provider theo Plan. **Kiểm thử/bằng chứng** — Input SHA khớp dù PNG lưu khác byte, digest PNG cho integrity, fixed scores, ảnh xoay, thiếu/trùng nhãn, NaN/ngoài miền, ROI sai nhãn/ảnh/bounds, fixture hỏng tách runtime, provenance tổng hợp và ảnh lạ không sinh điểm/ROI; FR-008/010/011, NFR-004, SC-003, R2/R6/R7.
- [ ] T011 [US2] **Codex** — Thực hiện latch, attempt registry, recovery startup/request, retry và finalize có điều kiện tại backend/app/modules/xray/analysis.py và backend/app/main.py. Thi hành [data-model.md](data-model.md#phân-tích-hiện-hành) cho xray_analyses.image_id, xray_analyses.status, xray_analyses.attempt_id, xray_analyses.started_at, xray_analyses.finished_at, xray_analyses.provider_id, xray_analyses.provider_version, xray_analyses.predictions, xray_analyses.error_code và xray_analyses.retryable. **Phụ thuộc** — T008–T010. **Kiểm thử/bằng chứng** — Barrier start/finish, restart, inactive attempt được reconcile qua GET/POST sau khi DB hồi phục, requester mất quyền, failed không mở replace, request lỗi validation/auth không mở latch, attempt cũ không ghi đè, commit mơ hồ và retry cùng ảnh; FR-001/006–010, SC-001–003, R1/R4.
- [ ] T012 [US2] **Codex** — Nối GET và POST analysis, intent run/retry, mã lỗi và audit vào backend/app/modules/xray/router.py, backend/app/modules/audit/service.py. **Phụ thuộc** — T011. **Kiểm thử/bằng chứng** — Targeted contract; cached terminal, in_progress, no_fixture, failed và 503 theo contract, không digest nội bộ; FR-001/007–010, NFR-001, SC-002/003.
- [ ] T013 [US2] **Antigravity** — Chốt bộ test tích hợp Mock và test concurrency có barrier trong backend/tests/test_xray_analysis_api.py. **Phụ thuộc** — T012. **Kiểm thử/bằng chứng** — Green T009, hai thứ tự replace/analyze, đồng thời run/retry, attempt cũ/restart, revoke và cả ba kết quả terminal; FR-006–011, NFR-004, SC-001–003, R1/R4/R7.
- [ ] T014 **Codex + Antigravity** — Backend Completion Gate, ghi biên bản tại specs/004-xray-management/tasks.md. **Phụ thuộc** — T001–T013 hoàn tất. **Kiểm thử/bằng chứng** — Revision chung có migration/constraints, OpenAPI parity sáu operation, D1–D6, validation, storage, rollback, concurrent, lifecycle/recovery, fixture provenance, audit và error matrix đều pass; pytest targeted X-ray, 002/003 affected regression, Ruff lint/format. Antigravity xác nhận bàn giao contract/provider. Mọi task Frontend chờ gate PASS.

## Phase 5 — US3 (P3), Phase D Frontend

Kiểm độc lập với ca có sẵn ảnh và kết quả Mock, gồm nhãn có ROI và thiếu ROI. US1/US2 UI nằm trong lượt tích hợp workspace sau gate.

- [ ] T015 [P] [US3] **Antigravity** — Tạo typed frontend API client cho sáu operation trong frontend/src/features/xray/api.ts và frontend/src/features/xray/api.test.ts. Tái dùng authorizedRequest, phân loại ảnh/analysis và lỗi. **Phụ thuộc** — T014. **Kiểm thử/bằng chứng** — Vitest sáu operation, body raw/PA, expected ID replace, run/retry và byte qua auth, không token trong URL; FR-001/003/005/006/009/012, SC-001–004.
- [ ] T016 [P] [US3] **Antigravity** — Làm viewer, toolbar, ROI transform và prediction panel trong frontend/src/features/xray/XrayViewer.tsx, frontend/src/features/xray/roi.ts, frontend/src/features/xray/PredictionPanel.tsx và frontend/src/features/xray/viewer.test.tsx. **Phụ thuộc** — T014, dùng view model từ contract. **Kiểm thử/bằng chứng** — Vitest geometry và keyboard với orientation chuẩn, tỷ lệ, lề fit, zoom/pan/resize/reset, chọn hai chiều, score Mock, cảnh báo, nhãn thiếu ROI, no_fixture và responsive; FR-010–012, NFR-003, SC-003/004, R6/R7.
- [ ] T017 [US3] **Antigravity** — Nối workspace, upload/replace dialog và analysis actions qua frontend/src/features/xray/XrayWorkspace.tsx, frontend/src/features/xray/XrayUploadDialog.tsx và frontend/src/features/medical-record/CaseDetailPage.tsx. **Phụ thuộc** — T015–T016. **Kiểm thử/bằng chứng** — frontend/src/features/xray/workspace.test.tsx kiểm A→B→A, X1→X2, upload/replace/analyze pending, ảnh/kết quả đến muộn, revoke/logout/unmount, object URL revoke, lỗi và trạng thái tải/empty; FR-001/003/005/006/008/009/012, SC-001–004, R5/R7.

## Phase 6 — Phase E Integration

- [ ] T018 [P] **Antigravity** — Kiểm real stack, Playwright và visual evidence tại frontend/e2e/xray-management.spec.ts và specs/004-xray-management/tasks.md. **Phụ thuộc** — T017. **Kiểm thử/bằng chứng** — DOCTOR/STAFF, ngoài ca/ADMIN, replace trước/sau start, ba điểm, ROI ở desktop và 390 px, ảnh ngoài fixture, switch ca, affected 003 browser regression và screenshot tổng hợp gắn revision; SC-001–004, R5–R7.
- [ ] T019 [P] **Codex** — Mở rộng workflow tại .github/workflows/foundation.yml với storage X-ray riêng, quyền, hard-link smoke và cleanup mọi outcome, symlink Linux thật, giữ readiness/002/003. **Phụ thuộc** — T017 và tên/nhãn E2E đã chốt trong quickstart. **Kiểm thử/bằng chứng** — Kiểm YAML/runner config, log preflight/cleanup và bằng chứng CI tại T022, không khóa T018 vào thay đổi YAML khi chạy local; NFR-001/004, SC-002, R8.

## Phase 7 — Phase F Acceptance và cross-cutting

- [ ] T020 **Independent Reviewer** — Review độc lập trên cùng revision design/code/contract, ghi verdict tại specs/004-xray-management/tasks.md. **Phụ thuộc** — T018–T019. **Kiểm thử/bằng chứng** — R1–R8, D1–D6, file/DB, audit, lifecycle và ROI; ghi finding ID, mức độ, evidence và Go/No-Go. Ghi riêng xác nhận chuyên gia về thuật ngữ, nhãn và cảnh báo theo constitution.
- [ ] T021 **Codex + Antigravity** — Remediate findings theo ownership, cập nhật specs/004-xray-management/tasks.md và module được finding chỉ rõ. **Phụ thuộc** — T020. **Kiểm thử/bằng chứng** — Root cause, targeted rerun và affected regression, Reviewer đóng finding hoặc xác nhận không có finding cần sửa.
- [ ] T022 **Codex** — Required CI và full regression trên revision cuối qua .github/workflows/foundation.yml. **Phụ thuộc** — T021. **Kiểm thử/bằng chứng** — Cùng SHA/tree cho Backend, Frontend, E2E, lint/format/typecheck/build, migration, storage, no-secret checks, không giảm assertion/skip để PASS. Ghi URL/run và kết quả thật ở specs/004-xray-management/tasks.md.
- [ ] T023 **Người dùng** — Nghiệm thu Web + Mock trên revision đạt CI theo specs/004-xray-management/quickstart.md. **Phụ thuộc** — T022 và verdict review cuối phù hợp. **Kiểm thử/bằng chứng** — Đối chiếu SC-001–004 và lưu xác nhận riêng tại specs/004-xray-management/tasks.md. MT2 vẫn là mục tiêu nghiên cứu.
- [ ] T024 **Codex** — Chuẩn bị hồ sơ PR từ codex/update, cập nhật PROJECT.md và specs/004-xray-management/tasks.md. **Phụ thuộc** — T023. **Kiểm thử/bằng chứng** — Đối chiếu diff/spec/CI, link revision, verdict, acceptance và scope; quyền push/merge theo người dùng.

## Dependencies & Execution Order

- Chuỗi gate: T001 → T002/T003 → T004/T005/T006 → T007 → T008. T009/T010 có thể chuẩn bị ngay sau foundation, đồng bộ theo lịch working tree. T008/T009/T010 → T011 → T012 → T013 → T014 → T015/T016 → T017 → T018/T019 → T020 → T021 → T022 → T023 → T024.
- US1: T004, T005 và T006 tách file API test, validation và storage. US2: T009 và T010 tách contract test và provider. US3: T015 và T016 tách client và viewer. Điều phối lần lượt trong cùng checkout. Không hai owner chỉnh cùng file.
- Batch đề xuất: Codex T001–T003, tiếp theo Backend ảnh T004–T008. Antigravity T009–T010 sau foundation dưới contract và provider boundary do Codex chốt, bàn giao cho Codex T011–T012; Antigravity T013 và cùng Codex chốt T014. Sau gate Antigravity làm T015–T018, Codex chuẩn bị T019. Effort cân bằng theo rủi ro giao dịch/DB/CI ở Codex và provider/UI/visual/E2E ở Antigravity.
- Targeted kiểm từng phần, lỗi sửa root cause và chạy lại ca lỗi rồi affected regression. Full regression tại T022. Chưa chạy kiểm thử ứng dụng ở phiên tạo task.

## Traceability

| Yêu cầu | Task |
| --- | --- |
| FR-001, NFR-001, SC-002 | T003–T004, T006–T009, T011–T014, T017–T019 |
| FR-002–004, NFR-002, SC-001 | T001–T005, T007–T008, T011, T013–T015, T017–T018 |
| FR-005–007 | T002, T004, T006–T008, T011–T012, T015, T017–T019 |
| FR-008–010, NFR-004, SC-003 | T002, T009–T018, T022–T023 |
| FR-011–012, NFR-003, SC-004 | T010, T013, T015–T018, T022–T023 |

| Rủi ro của phiên Tasks | Coverage |
| --- | --- |
| R1 Interrupted analysis | T011–T014 |
| R2 Hai hash | T005–T006, T010, T014 |
| R3 Giới hạn tài nguyên | T001, T005–T006, T014 |
| R4 Replace consistency | T004, T006–T008, T011–T014, T018 |
| R5 Async isolation | T017–T018 |
| R6 ROI correctness | T010, T016–T018 |
| R7 Clinical safety | T004–T005, T008, T010, T013, T016–T018, T023 |
| R8 CI readiness | T001, T006, T019, T022 |
