# Tasks: Telemedicine Consultation

**Input**: [Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Research](research.md) · [Technical Spike](technical-spike.md) · [OpenAPI](contracts/telemedicine-consultation.openapi.json) · [Quickstart](quickstart.md)

**Branch**: `codex/update` · **Baseline**: Feature 005 COMPLETE (`72251c6`), Alembic `0006_report_audit`, React `18.3.1` + `@zoom/meetingsdk` `6.10.5` (`3b51af9`, Dependency Regression Gate PASS trên Hosted Linux x64 CI Run `47820272978`).

**Nguyên tắc triển khai**:
- Toàn bộ Backend (`T001`–`T011`) phải hoàn thành và đạt **Backend Completion Gate (`T012`)** trước khi bắt đầu Frontend (`T013`–`T016`).
- Phân bổ effort xấp xỉ **50:50** giữa **Codex** (DB/migration, authorization, API, transactions, Zoom auth backend, CI) và **Antigravity** (Export PDF/JSON renderer, Mock Zoom adapter/tests, Typed API client, Doctor Report Editor, Consultation Workspace, Zoom Component View, responsive layout, Vitest, Playwright E2E).
- Mỗi task chỉ đánh dấu `[X]` khi có bằng chứng chạy thực tế. Automated CI dùng Mock Zoom adapter; Live Zoom OAuth/identity checkpoint (`T021`) và Live Zoom acceptance (`T022`) tách riêng. Không đánh dấu KPI MT3 (`SC-005`) đã đạt khi chưa đo thực nghiệm.

---

## Phase 1 — Setup & Foundational Infrastructure (Codex)

**Purpose**: Khởi tạo schema PostgreSQL, migration `0007_doctor_report_consultation`, DTO/OpenAPI schemas, idempotency receipt, D1–D6 authorization và Zoom adapter protocol làm nền tảng cho toàn bộ US1–US3.

- [x] T001 **Codex** — Tạo SQLAlchemy models, đăng ký metadata và migration `0007_doctor_report_consultation` nối tiếp `0006_report_audit` trong `backend/app/db/consultation_models.py`, `backend/app/db/__init__.py`, `backend/migrations/versions/0007_doctor_report_consultation.py`, kèm `backend/tests/test_consultation_models.py`. Áp dụng đầy đủ ràng buộc và composite FK/unique/partial-unique/trigger bất biến theo [data-model.md](data-model.md): `doctor_report_drafts` (`doctor_report_drafts.id`, `doctor_report_drafts.case_id`, `doctor_report_drafts.ai_report_id`, `doctor_report_drafts.owner_user_id`, `doctor_report_drafts.revision`, `doctor_report_drafts.schema_version`, `doctor_report_drafts.working_content`, `doctor_report_drafts.created_at`, `doctor_report_drafts.updated_at`), `confirmed_report_versions` (`confirmed_report_versions.id`, `confirmed_report_versions.case_id`, `confirmed_report_versions.version`, `confirmed_report_versions.ai_report_id`, `confirmed_report_versions.draft_id`, `confirmed_report_versions.draft_revision`, `confirmed_report_versions.confirmed_by`, `confirmed_report_versions.confirmed_at`, `confirmed_report_versions.schema_version`, `confirmed_report_versions.content_snapshot`), `confirmed_report_current` (`confirmed_report_current.case_id`, `confirmed_report_current.confirmed_report_id`), `consultations` (`consultations.id`, `consultations.case_id`, `consultations.sequence`, `consultations.host_doctor_id`, `consultations.confirmed_report_id`, `consultations.revision`, `consultations.state`, `consultations.created_at`, `consultations.started_at`, `consultations.completed_at`), `consultation_meetings` (`consultation_meetings.case_id`, `consultation_meetings.consultation_id`, `consultation_meetings.provider`, `consultation_meetings.meeting_key`, `consultation_meetings.provider_meeting_number`, `consultation_meetings.provider_account_id`, `consultation_meetings.provider_host_user_id`, `consultation_meetings.binding_revision`, `consultation_meetings.observation`, `consultation_meetings.observed_at`), `consultation_outcomes` (`consultation_outcomes.case_id`, `consultation_outcomes.consultation_id`, `consultation_outcomes.notes`, `consultation_outcomes.result`, `consultation_outcomes.saved_by`, `consultation_outcomes.saved_at`), `consultation_feature_mutation_receipts` (`consultation_feature_mutation_receipts.actor_user_id`, `consultation_feature_mutation_receipts.case_id`, `consultation_feature_mutation_receipts.operation`, `consultation_feature_mutation_receipts.target_key`, `consultation_feature_mutation_receipts.idempotency_key`, `consultation_feature_mutation_receipts.request_digest`, `consultation_feature_mutation_receipts.resource_id`, `consultation_feature_mutation_receipts.committed_revision`, `consultation_feature_mutation_receipts.status_code`, `consultation_feature_mutation_receipts.created_at`) và mở rộng scoped audit actions trong `audit_logs` (`audit_logs.actor_user_id`, `audit_logs.action`, `audit_logs.outcome`, `audit_logs.occurred_at`, `audit_logs.case_id`, `audit_logs.reason_code`). Kiểm upgrade từ `0006`, trigger chặn UPDATE/DELETE trên `confirmed_report_versions`, downgrade khi trống, từ chối downgrade khi có dữ liệu 006 và re-upgrade trên PostgreSQL 17.9. **Phụ thuộc** không. **Trace** FR-001–008, NFR-001, NFR-003, SC-001–004.

- [x] T002 **Codex** — Chốt Pydantic DTOs khớp [OpenAPI 3.1](contracts/telemedicine-consultation.openapi.json), helper canonical request digest / idempotency receipt, D1–D6 authorization helpers và Zoom adapter/OAuth interface trong `backend/app/modules/consultations/schemas.py`, `backend/app/modules/consultations/authorization.py`, `backend/app/modules/consultations/zoom_adapter.py`, `backend/tests/test_consultation_contract.py`. Áp dụng đúng ma trận vai trò (DOCTOR phụ trách, DOCTOR member, STAFF chỉ xem summary cơ bản, ADMIN/ngoài ca bị từ chối), kiểm Origin/CSRF cho mutation, kiểm scope ca trước quyền thao tác và khóa `identity → case`. Chốt interface `ZoomAdapterProtocol` để Antigravity triển khai export renderer (`T005`–`T006`) và Mock Zoom adapter (`T011`). **Phụ thuộc** T001. **Trace** FR-001–008, NFR-001–003, SC-001–002, D006-01–03.

**Acceptance evidence — Batch 1 (working tree trước commit)**:
- PostgreSQL `17.9` ARM64 (`aarch64`), pinned OCI index `sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641`; migration/schema/constraint + DTO/OpenAPI parity + D1–D6/case authorization targeted suite: `15 passed` (`test_consultation_models.py`, `test_consultation_contract.py`, `test_case_authorization.py`).
- Pydantic component inventory: 30/30 tên schema; property/required sets khớp contract. Zoom host/participant DTO tách ZAK; participant adapter signing interface không nhận tham số ZAK.
- Ruff check và format check trên toàn bộ file Batch 1: PASS; `git diff --check`: PASS.
- Không chạy full backend pytest, frontend suites hoặc thay đổi production dependencies.

**Checkpoint**: Foundation sẵn sàng — có thể triển khai Backend US1–US3 theo thứ tự phụ thuộc.

---

## Phase 2 — User Story 1: Backend Doctor Report Draft, Confirm & History (Codex)

**Goal**: Bác sĩ đủ quyền mở bản AI của ca, lưu nháp riêng theo tác giả, xác nhận bất biến có lịch sử và provenance, xử lý stale/conflict/retry.

**Independent Test**: Dùng ca tổng hợp có 2 bản AI và 2 bác sĩ đủ quyền trên PostgreSQL 17.9 để kiểm nháp riêng, confirm cạnh tranh, stale source và lịch sử mà không cần Zoom.

- [x] T003 [US1] **Codex** — Viết test-first trong `backend/tests/test_doctor_report_transactions.py` và `backend/tests/test_doctor_report_api.py` bao phủ: lưu nháp (`doctor_report_drafts.working_content`, `doctor_report_drafts.revision`), chặn sửa nháp người khác và STAFF/ADMIN, stale source trước/sau confirm, two-connection confirm race trên cùng `confirmed_report_current.confirmed_report_id`, replay cùng idempotency key (`consultation_feature_mutation_receipts.idempotency_key`, `consultation_feature_mutation_receipts.request_digest`), lost-ACK re-read, cross-case 404 và lịch sử cursor. Ghi failing assertions trước khi viết service/router. **Phụ thuộc** T002. **Trace** FR-001–004, NFR-001, NFR-003, SC-001–002, A1.1–A1.4.

- [x] T004 [US1] **Codex** — Triển khai doctor report draft, confirm, stale check, history và audit trong `backend/app/modules/consultations/report_service.py`, `backend/app/modules/consultations/router.py`, `backend/app/main.py`, `backend/app/modules/audit/service.py`. Gắn 5 OpenAPI operations: `getDoctorReportWorkspace`, `saveDoctorReportDraft`, `confirmDoctorReport`, `listConfirmedDoctorReports`, `getConfirmedDoctorReport`. Bảo đảm tái sử dụng provenance/fingerprint 005, không cho tạo source/citation mới phía client, ghi `confirmed_report_versions` + `confirmed_report_current` + `consultation_feature_mutation_receipts` + `audit_logs` nguyên tử trong cùng transaction. Chạy pass toàn bộ T003. **Phụ thuộc** T003. **Trace** FR-001–004, NFR-001, NFR-003, SC-001–002, A1.1–A1.4.


**Acceptance evidence — Batch 2 (working tree trước commit)**:
- T003 test-first: runtime OpenAPI test đỏ trước implementation do thiếu `/doctor-reports`; sau implementation suite T003 (`test_doctor_report_transactions.py`, `test_doctor_report_api.py`) đạt `7 passed` trên PostgreSQL `17.9 (Debian 17.9-1)`, pinned OCI index `sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641` (ARM64/aarch64).
- Bao phủ draft revision/owner isolation, STAFF/ADMIN/cross-case authorization, source stale trước và sau confirm, concurrent confirm hai kết nối, same-key replay/key conflict, lost-ACK receipt reread, bất biến snapshot, audit/receipt, history cursor exclusive, CSRF và runtime OpenAPI 5 operations.
- Combined T003 + consultation contract + report API/read suite: `16 passed`; một lượt suite regression rộng hơn có assertion pass nhưng lỗi lúc fixture teardown `DROP SCHEMA ... CASCADE` do `statement_timeout=1s` trong container ARM64 emulation. Không có assertion regression thất bại; không sửa fixture ngoài scope.
- Ruff check + format check và `git diff --check`: PASS. Không chạy full backend pytest; không đổi dependencies.
---

## Phase 3 — User Story 1: Backend Export PDF/JSON Batch (Antigravity) & Export Route (Codex)

**Goal**: Xuất bản bác sĩ đã xác nhận ra PDF (tiếng Việt đủ dấu, layout rõ nguồn AI vs bác sĩ) và JSON từ cùng một projection, kiểm quyền trước và sau render.

**Independent Test**: Dùng `confirmed_report_versions` fixture lưu sẵn để kiểm projection, font tiếng Việt, escaping và thu hồi quyền giữa quá trình render.

- [x] T005 [US1] **Antigravity** — Viết test-first trong `backend/tests/test_doctor_report_export_renderer.py` cho projection dùng chung và PDF/JSON renderer: tiếng Việt đủ dấu 2 trang, phân tách rõ AI text/provenance và nội dung bác sĩ chỉnh sửa/bổ sung, cảnh báo nguồn stale hoặc unavailable từ [data-model.md](data-model.md) (`confirmed_report_versions.content_snapshot`, `confirmed_report_versions.confirmed_by`, `confirmed_report_versions.confirmed_at`), escaping ký tự đặc biệt/URL/path chỉ là text, và failure handling. Ghi fail có ý nghĩa trước code. **Phụ thuộc** T004 và DTO T002. **Trace** FR-002–003, NFR-001, NFR-003, SC-001, A1.2–A1.3.

- [x] T006 [US1] **Antigravity** — Triển khai shared confirmed report projection và PDF/JSON renderer trong `backend/app/modules/consultations/export.py`, tái sử dụng Noto Sans static TTF assets và pattern an toàn của Feature 005 (`backend/app/modules/reports/export.py`), không resolve remote/local refs, giữ nguyên provenance và cảnh báo lịch sử. Chạy pass toàn bộ T005 trên Windows/Linux. **Phụ thuộc** T005. **Trace** FR-002–003, NFR-001, NFR-003, SC-001, A1.2–A1.3.

- [x] T007 [US1] **Antigravity (Batch 3 scope — Export API)** — Viết test export API (`backend/tests/test_doctor_report_export_api.py`) và gắn operation `exportConfirmedDoctorReport` vào `backend/app/modules/consultations/router.py`, `backend/app/modules/consultations/report_service.py`. Render ngoài DB write lock, tái kiểm quyền & projection trước khi phát tệp, `Cache-Control: no-store`, ghi `audit_logs` metadata an toàn (`DOCTOR_REPORT_EXPORTED`) và chặn 403/404/409 khi revoke hoặc đổi projection giữa render. **Phụ thuộc** T006. **Trace** FR-003–004, NFR-001, NFR-003, SC-002, A1.2–A1.4.

**Acceptance evidence — Batch 3 (Confirmed Report PDF/JSON Export)**:
- PostgreSQL `17.9` (`PostgreSQL 17.9 (Debian 17.9-1.pgdg12+1) on aarch64-unknown-linux-gnu`), container cô lập `telemedicine-batch3-pg` (ARM64 `sha256:ad336eb48dd8acc9fbe1e788ea3f24d566032f62f3a9bda3c0ec59f9299397c1` thuộc pinned OCI index `sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641`), Alembic `0006_report_audit` + schema `0007` qua fixture.
- Targeted & affected regression (`test_doctor_report_export_renderer.py`, `test_doctor_report_export_api.py`, `test_report_export_renderer.py`, `test_consultation_contract.py`, `test_doctor_report_api.py`): **24 passed, 0 failed, 0 skipped, 0 errors** (78.88s).
- Lưu ý teardown ARM64: lượt chạy gộp 37 tests trước đó có `36 passed` nhưng gặp 3 teardown `ERROR` (`DROP SCHEMA ... CASCADE` vượt `statement_timeout=1s` trên `test_report_export_api.py` và `test_doctor_report_transactions.py` dưới emulation ARM64); không coi lượt 37-test đó là full PASS.
- Ruff `check .` (`All checks passed!`) và `ruff format --check .` (`142 files already formatted`): PASS.
- Bàn giao cho **Codex** triển khai tiếp **T008–T010** (Consultation lifecycle, outcome & Zoom auth/OAuth/JWT/ZAK).

**Checkpoint**: US1 Backend hoàn chỉnh và kiểm thử độc lập đạt.

---

## Phase 4 — User Stories 2 & 3: Backend Consultation Lifecycle, Outcome & Zoom Auth (Codex)

**Goal**: Quản lý vòng đời hội chẩn (`PREPARING → IN_PROGRESS → COMPLETED`), ghim bản xác nhận, lưu ghi chú/kết quả, kiểm định danh Zoom host qua confidential OAuth (`GET /users/me` + `GET /users/me/zak`) và cấp SDK JWT/Meeting Link theo quyền.

**Independent Test**: Kiểm tra PostgreSQL constraints, lifecycle transitions, outcome atomic save, idempotency, D1–D6 và Zoom credential rules trên API.

- [x] T008 [US2] [US3] **Codex** — Viết test-first trong `backend/tests/test_consultation_lifecycle.py` và `backend/tests/test_consultation_api.py` bao phủ: partial unique index một phiên chưa hoàn tất mỗi ca (`consultations.state`), re-pin hợp lệ khi `PREPARING` và chặn re-pin khi `IN_PROGRESS`/`COMPLETED`, kiểm `consultations.host_doctor_id` / `consultations.confirmed_report_id` / `consultations.revision` lúc start, lưu nháp `consultation_outcomes.notes` / `consultation_outcomes.result`, chặn complete khi `result` rỗng/blank, complete nguyên tử (`consultations.completed_at`, `consultation_outcomes.saved_by`, `consultation_outcomes.saved_at`), đóng băng quyền khi chủ trì mất quyền (D006-03), STAFF chỉ xem summary cơ bản, và retry/lost-ACK với `consultation_feature_mutation_receipts`. Ghi fail trước code. **Phụ thuộc** T007. **Trace** FR-005, FR-007–008, NFR-001, NFR-003, SC-002, SC-004, A2.1, A2.3–A2.4, A3.1–A3.3.

- [x] T009 [US2] [US3] **Codex** — Triển khai consultation lifecycle, preparation/re-pin, outcome & complete service và FastAPI routes trong `backend/app/modules/consultations/service.py`, `backend/app/modules/consultations/router.py` cho 7 OpenAPI operations: `listConsultations`, `createConsultation`, `getConsultation`, `updateConsultationPreparation`, `startConsultation`, `saveConsultationOutcome`, `completeConsultation`. Bảo đảm khóa `identity → case`, `consultations.sequence` tăng dần, timestamp checks (`started_at`, `completed_at`), không tự đóng phiên khi rời Zoom, và audit metadata tối thiểu. Chạy pass T008. **Phụ thuộc** T008. **Trace** FR-005, FR-007–008, NFR-001, NFR-003, SC-002, SC-004, A2.1, A2.3–A2.4, A3.1–A3.3.

- [x] T010 [US2] **Codex** — Triển khai Zoom room alias registry phía server, SDK JWT HS256 signing, confidential OAuth state/cookie/callback, identity binding (`GET /users/me` scope `user:read:user`), ZAK acquisition (`GET /users/me/zak` scope `user:read:zak`), ephemeral in-RAM ZAK grant store (1 worker) và Meeting Link fallback trong `backend/app/modules/consultations/zoom_oauth.py`, `backend/app/modules/consultations/zoom_service.py`, `backend/app/modules/consultations/router.py` cho 3 OpenAPI operations: `issueConsultationJoinConfig`, `beginConsultationZoomAuthorization`, `completeConsultationZoomAuthorization`. Áp dụng [data-model.md](data-model.md) (`consultation_meetings.meeting_key`, `consultation_meetings.provider_meeting_number`, `consultation_meetings.provider_account_id`, `consultation_meetings.provider_host_user_id`, `consultation_meetings.binding_revision`, `consultation_meetings.observation`), network I/O ngoài DB transaction, tái kiểm quyền/binding sau OAuth I/O, host role 1 nhận ZAK hợp lệ, participant role 0 không nhận ZAK, trả `ZOOM_HOST_AUTH_REQUIRED` khi hết hạn, redact OAuth query và không log secret/JWT/ZAK/passcode. **Phụ thuộc** T009. **Trace** FR-005–006, NFR-001–004, SC-002–003, A2.1–A2.4, R7.

---

**Acceptance evidence — Batch 4**

- PostgreSQL 17.9 ARM64, container cô lập từ OCI index pinned của dự án. Lượt cuối 24 passed, 0 failed, 0 skipped, 0 errors. Lượt regression riêng cho consultation models, DTO/authorization và doctor report transactions: 30 passed trong suite kết hợp trước lượt cuối.
- Runtime OpenAPI đủ 16 operations theo path, method, status và security. Lifecycle kiểm thử tạo và start cạnh tranh, re-pin, quyền host, STAFF summary, rollback, lost commit ACK và receipt replay.
- OAuth dùng HTTP transport giả lập. State/cookie, replay, identity mismatch trước ZAK, role 1/0, ZAK expiry, participant không nhận ZAK và fallback đã kiểm. Giữ T021 cho live confidential HTTPS.
- T007 trả đúng 409 khi projection đổi. Fixture cleanup dùng timeout riêng 30 giây trong transaction dọn schema. Regression teardown đạt. Ruff check, Ruff format check và git diff --check đạt.

## Phase 5 — User Story 2: Backend Mock Zoom Adapter & OAuth Security Tests (Antigravity)

**Goal**: Hoàn thiện Mock Zoom adapter cho CI/E2E và bộ unit/integration tests kiểm chứng đầy đủ OAuth state, identity mismatch, ZAK expiry và redaction mà không cần credential Zoom thật.

**Independent Test**: Chạy `pytest` với Mock Zoom adapter trên toàn bộ kịch bản OAuth/ZAK/join/fallback.

- [x] T011 [US2] **Antigravity** — Triển khai `MockZoomAdapter` (`backend/app/modules/consultations/mock_zoom_adapter.py`) theo `ZoomAdapterProtocol` của `T002` và viết test suite (`backend/tests/test_zoom_adapter_and_oauth.py`) kiểm chứng: OAuth state dùng 1 lần, callback cookie/session binding, `GET /users/me` user/account mismatch bị từ chối, `consultation_meetings.binding_revision` đổi làm mất hiệu lực grant, thu hồi quyền giữa các bước, host ZAK expiry trả `ZOOM_HOST_AUTH_REQUIRED`, participant role 0 không bao giờ nhận ZAK, redaction query/log không rò secret/ZAK/passcode, và network I/O nằm ngoài DB lock. **Phụ thuộc** T010 và T002. **Trace** FR-005–006, NFR-001–004, SC-002–003, A2.2–A2.4, Quickstart Checkpoint OAuth #2.

**Acceptance evidence — Batch 5 (T011)**:
- PostgreSQL `17.9` ARM64 (`aarch64`), container cô lập `telemedicine-t011-pg` từ pinned OCI index `sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641` (đã dọn sau kiểm thử), Alembic `0006_report_audit` + schema `0007` qua fixture.
- Targeted T011 + affected T010/contract suite (`test_zoom_adapter_and_oauth.py`, `test_consultation_api.py`, `test_consultation_lifecycle.py`, `test_consultation_contract.py`): **38 passed, 0 failed, 0 skipped, 0 errors** (273.85s).
- Ruff `check .` (`All checks passed!`), `ruff format --check .` (`149 files already formatted`) và `git diff --check`: PASS.
- Chưa xác nhận `T021` (Live Confidential HTTPS OAuth + Zoom identity binding) và `T022` (Live Zoom acceptance + mobile fallback); bàn giao **Codex** thực hiện **Backend Completion Gate `T012`**.

---

## Phase 6 — Backend Completion Gate (Codex)

**Purpose**: Chốt toàn bộ Backend, OpenAPI parity và migration trước khi mở Frontend.

- [x] T012 **Codex · Backend Completion Gate** — Xác minh và ghi bằng chứng tại `specs/006-telemedicine-consultation/tasks.md` theo [Quickstart](quickstart.md):
  - Migration `0006 → 0007` upgrade, `alembic current --check-heads`, downgrade trống, từ chối downgrade khi có dữ liệu/audit 006 và re-upgrade trên PostgreSQL 17.9.
  - Runtime OpenAPI 3.1 parity cho đủ **16 operations** và **232 internal references** trong [telemedicine-consultation.openapi.json](contracts/telemedicine-consultation.openapi.json).
  - Concurrency/constraint tests, D1–D6 authorization, audit metadata, Vietnamese PDF export portability và Mock Zoom adapter tests.
  - Chạy Ruff (`check` + `format --check`), `uv run --locked pytest -k "doctor_report or consultation or zoom"` và affected regression 002–005 trên PostgreSQL 17.9.
  - Bàn giao revision/tree, lệnh, kết quả và contract đã khóa cho Antigravity. **Frontend production (`T013`–`T016`) chỉ mở khi T012 PASS.** **Phụ thuộc** T011. **Trace** FR-001–008, NFR-001–004, SC-001–004, G1–G5.

---

**T012 — Backend Completion Gate PASS**

- Revision baseline `de67e5676f8c2bc208a056c35e1ed677d05a6f23`. PostgreSQL 17.9 ARM64 theo OCI index pinned. Fresh Alembic upgrade và `current --check-heads` xác nhận `0007_doctor_report_consultation`. Suite targeted `-k "doctor_report or consultation or zoom"`: 58 passed, 777 deselected, 0 failed/skipped/errors.
- Remediation `b2b4020dfaca1369396f2426f14b0fb652215931`: thêm mô tả header phản hồi lỗi OAuth callback. Suite OpenAPI/transport đạt 19 passed. Đối chiếu 16 operations về path, method, status, security, tham số và response headers. Phân giải 232 internal references. Ruff check, Ruff format check và diff check đạt.
- [Draft PR #25](https://github.com/duy-301205/telemedicine-ai-assistant/pull/25) · [Full-stack CI 47885299792](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47885299792). PR head `5a69f730bf0fe8582e91043849dac9dc465bd490`, CI checkout `47ceb13d07731304ca37977a2e85149f3c9d4c0c`, cùng tree `72a603be181fe9615a94ded20157cad0ef4bd5bc`.
- Hosted Ubuntu 24.04 x64. PostgreSQL 17.9 từ OCI index `sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641`. Fresh migration lên `0007_doctor_report_consultation (head)`. Ruff, format và Linux storage đều đạt. Full Backend **835 pass**, Vitest **106 pass**, Playwright **13 pass**. Kết quả cuối mỗi job có 0 failed, skipped và errors.
- Run đầu phát hiện 3 assertion phụ thuộc phạm vi cũ. Commit `5a69f73` tách các operation Feature 006 đã khai báo khỏi kiểm kê Feature 003 và đối chiếu đúng constraint ở migration 0004. Kiểm thử lại cục bộ đạt 29 contract và 5 migration. Ở run cuối, test X-ray viewer lỗi một lần và đạt khi chạy lại Frontend ở attempt 2 trên cùng SHA/tree.
- Bàn giao [Quickstart](quickstart.md) cho Antigravity T013–T016. Các checkpoint T018 và T020–T024 giữ nguyên.

---

## Phase 7 — Frontend Implementation: US1–US3 (Antigravity)

**Goal**: Xây dựng typed API client, Doctor Report Editor/History/Export, Consultation Workspace và Zoom Component View (`@zoom/meetingsdk/embedded` lazy-loaded trên single React 18.3.1 runtime) tích hợp vào `CaseDetailPage` theo Design System hiện hành.

**Independent Test**: Full Vitest suite kiểm chứng client, editor, workspace, Zoom SDK lifecycle/cleanup/resize/no-overflow và fallback trên desktop & 390px mobile.

- [x] T013 [US1] [US2] [US3] **Antigravity** — Viết Vitest test-first và triển khai typed API client trong `frontend/src/features/consultations/api.ts` và `frontend/src/features/consultations/api.test.ts` khớp đủ 16 OpenAPI operations, idempotency key headers, CSRF/session credentials, xử lý 409 conflict/re-read, 503/unknown commit re-read, `ZOOM_HOST_AUTH_REQUIRED`, history cursor và authenticated PDF/JSON blob download + cleanup. **Phụ thuộc** T012 PASS. **Trace** FR-001–008, NFR-001–003, SC-001–004, A1.1–A3.3. *(Đã xong: 4/4 Vitest PASS trong `api.test.ts`)*

- [x] T014 [US1] **Antigravity** — Xây dựng Doctor Report Editor, Confirmed Report Viewer và Vitest tests trong `frontend/src/features/consultations/DoctorReportEditor.tsx`, `frontend/src/features/consultations/ConfirmedReportViewer.tsx`, `frontend/src/features/consultations/doctorReport.test.tsx`. Hiển thị bản AI bất biến cạnh nội dung bác sĩ chỉnh sửa (giữ provenance, không sửa citation), draft save/conflict/stale warning, confirm, lịch sử phiên bản xác nhận và nút xuất PDF/JSON. Bảo đảm tách biệt rõ bản AI sơ bộ và bản bác sĩ xác nhận. **Phụ thuộc** T013. **Trace** FR-001–004, SC-001, A1.1–A1.4. *(Đã xong: 3/3 Vitest PASS trong `doctorReport.test.tsx`)*

- [x] T015 [US2] [US3] **Antigravity** — Xây dựng Consultation Workspace, Zoom Component View panel và Vitest tests trong `frontend/src/features/consultations/ConsultationWorkspace.tsx`, `frontend/src/features/consultations/ZoomMeetingPanel.tsx`, `frontend/src/features/consultations/consultationWorkspace.test.tsx`, tích hợp vào `frontend/src/features/medical-record/CaseDetailPage.tsx` và `frontend/src/styles/global.css`. Đáp ứng đầy đủ Frontend Acceptance:
  - Lazy-load `@zoom/meetingsdk/embedded` (`ZoomMtgEmbedded`) trong single React 18.3.1 runtime; tách hoàn toàn chunk Zoom khỏi initial bundle.
  - Giới hạn panel theo chiều rộng workspace (`min-width: 0` cho grid/flex), `ResizeObserver` cập nhật kích thước SDK, không tràn container và **không horizontal overflow** ở desktop và breakpoint hẹp.
  - Giữ nguyên Design System và các viewer hồ sơ/ảnh X-quang/ROI/báo cáo/checklist 003–005 hoạt động đồng thời trong workspace.
  - Cleanup SDK (`leave`/`destroy`), giải phóng camera/mic và hủy stale callbacks theo request epoch khi đổi ca, unmount, StrictMode remount, mất quyền hoặc logout.
  - Mobile fallback & embed-error fallback bằng Meeting Link có đường quay về ca; tách biệt trạng thái Zoom meeting quan sát được với trạng thái nghiệp vụ hội chẩn (`PREPARING`/`IN_PROGRESS`/`COMPLETED`); xử lý `ZOOM_HOST_AUTH_REQUIRED` chuyển hướng OAuth an toàn; form ghi chú/kết quả và kết thúc phiên. **Phụ thuộc** T014. **Trace** FR-005–008, NFR-001–004, SC-002–004, A2.1–A2.4, A3.1–A3.3. *(Đã xong: 3/3 Vitest PASS trong `consultationWorkspace.test.tsx`; 18/18 file, 116/116 Vitest PASS; `vite build` tách chunk `component-view.es.min`)*

---

## Phase 8 — Integration & CI Pipeline (Antigravity + Codex)

**Goal**: Kiểm chứng end-to-end trên real-stack (PostgreSQL 17.9 + FastAPI + Vite + Playwright Chromium) với Mock Zoom adapter và cập nhật Required CI.

- [x] T016 [US1] [US2] [US3] **Antigravity** — Viết và chạy real-stack Playwright E2E trong `frontend/e2e/consultation.spec.ts` (cập nhật `frontend/playwright.config.ts` nếu cần) dùng Mock Zoom adapter, kiểm chứng: US1 (draft/confirm/stale/conflict/export), US2 (create/prepare/re-pin/start/join host & participant/fallback/RBAC D1–D6/cleanup khi đổi ca & logout/no horizontal overflow trên desktop & 390px), US3 (notes/outcome/complete/history/retry), cùng affected E2E 002–005. Ghi revision/tree và kết quả chạy. **Phụ thuộc** T015. **Trace** FR-001–008, NFR-001–004, SC-001–004, G1–G5. *(Đã xong: `admin-onboarding.setup.ts`, `readiness.spec.ts` online, `consultation.spec.ts` PASS 4/4, 1 skipped `real backend stopped` trên PostgreSQL 17.9 + FastAPI `ZOOM_ADAPTER_MODE=mock` + Vite dev server; Desktop 1280px & Mobile 390px overflow=false)*

- [x] T017 **Codex** — Tích hợp suite Feature 006 (Backend pytest, Frontend Vitest, Playwright E2E với Mock Zoom adapter) vào `.github/workflows/foundation.yml` giữ nguyên 3 Required CI jobs (`Backend`, `Frontend`, `Playwright E2E`) trên PostgreSQL 17.9 pinned (`sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641`). **Phụ thuộc** T016. **Trace** FR-001–008, NFR-001–004, SC-001–004.

---

## Phase 9 — Independent Review, Remediation & Final Required CI

**Purpose**: Đánh giá độc lập trước khi chạy Final Required CI và nghiệm thu Live Zoom.

**T017 — Integration verification PASS**

- [Draft PR #26](https://github.com/duy-301205/telemedicine-ai-assistant/pull/26) · [Full-stack CI 48003392569](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/48003392569). PR head `622fa16e6ade275d3ade0f722e14aff2601ff3c5`, CI checkout `c38b20e1114a11d1bf2014a1eb40a8acb8294648`, cùng tree `7e10a47160928947d9bcb4a1561f5e7cde6e8683`.
- Ubuntu 24.04 x64, PostgreSQL 17.9 OCI index `sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641`, Alembic head `0007_doctor_report_consultation`. Backend 835 pass, Vitest 117 pass, Playwright 14 pass gồm offline readiness. 0 fail/skip/error. Static checks và production build đạt.
- F-001: Playwright đo `scrollWidth/clientWidth` trước SDK 1280/1280, sau khởi tạo SDK mock 1280/1280 và 390/390, sau cleanup 390/390. Kiểm fallback và nút rời SDK. Đây là SDK mock trên browser với FastAPI thật cho OAuth/join config. Live layout thuộc T022.
- F-002: giữ regression import SDK cũ hoàn tất muộn sau khi ca mới join, chỉ tạo một client và teardown khi unmount. Suite workspace kiểm case switching, local leave và luồng OAuth. CI dùng room registry và host tổng hợp, intercept OAuth trên browser và chặn request Zoom thật.
- Run `48002697411` phát hiện editor có thể nhận thao tác trước khi workspace tải xong, khiến phản hồi ban đầu ghi đè thay đổi. `622fa16` khoá editor khi tải workspace. 3/3 targeted Vitest và full CI trên revision đã sửa đạt.
- Sẵn sàng bàn giao T018 độc lập. T020 vẫn là Final Required CI.

- [x] T018 **Reviewer độc lập** — Review độc lập toàn bộ code Backend/Frontend, OpenAPI 16-op parity, migration `0007`, D1–D6, idempotency/concurrency, Zoom OAuth/ZAK security, SDK cleanup/layout (`no horizontal overflow`), 002–005 regression và traceability; ghi revision và từng finding cùng verdict (GO/NO-GO) vào `specs/006-telemedicine-consultation/tasks.md`. **Phụ thuộc** T017. **Trace** NFR-001–004, SC-001–004.

**T018 — Independent Review GO (bằng chứng do người dùng cung cấp)**

- Reviewed HEAD `4ddffab59e02e6b8812de2a1972274e6d1a55a92`, tree `3de7daadbd7e06931667494e88369d040f226a3c`. Phạm vi toàn bộ Feature 006.
- 0 CRITICAL, 0 HIGH, 1 MEDIUM (F006-001: thiếu audit join denial), 1 LOW (F006-002: mã lỗi export 503 chưa nhất quán).
- Reviewer độc lập xác nhận closure từng finding trên revision remediation theo T019 trước khi mở T020.

- [X] T019 **Codex (Backend) & Antigravity (Frontend)** — Thực hiện scoped remediation cho các findings từ T018 (nếu có), chạy lại failed tests trước rồi affected regression, và để Reviewer độc lập xác nhận đóng từng finding trong `specs/006-telemedicine-consultation/tasks.md`. (Nếu T018 không có finding, ghi xác nhận không có remediation). **Phụ thuộc** T018. **Trace** NFR-001–004, SC-001–004.

**T019 — Independent Verification PASS (2026-12-08)**

- F006-001: ghi `CONSULTATION_JOIN_DENIED` trong transaction riêng sau rollback, chỉ dùng actor/ca đã xác minh và reason allowlist. Lỗi ghi audit phát cảnh báo an toàn và giữ phản hồi gốc. Regression kiểm STAFF, thiếu ZAK, sai state, chưa gắn phòng và ca ngoài phạm vi.
- F006-002: thống nhất `REPORT_EXPORT_FAILED` (503) trong service và runtime OpenAPI. Regression kiểm lỗi renderer và validation, no-store, không trả chi tiết nội bộ và không thêm audit thành công.
- PostgreSQL 17.9 ARM64 pinned OCI index, container cô lập. 41 passed, 0 fail/skip/error trong Zoom OAuth, confirmed export, consultation OpenAPI và contract. Ruff check, Ruff format check và diff check đạt. Đây là lượt kiểm thử remediation trước xác nhận cuối.

- Reviewer độc lập chốt **GO** trên SHA `83fd22a227b143b2ab39bd1522cc1f372d77795f`, tree `0f9e222d16de5e2c427c4022384c0eb1d5e810d3`. F006-001 **CLOSED**, F006-002 **CLOSED**. Bốn failure boundaries của confirmed export đạt 503/no-store, redaction, cleanup và không ghi SUCCESS audit. Không phát hiện regression.

- [X] T020 **Codex** — Chạy full regression và xác minh Final Required CI trên `.github/workflows/foundation.yml` cho revision cuối sau T019; ghi Run ID, URL, SHA/tree, counts (pytest, Vitest, Playwright online + offline readiness, static checks/build) và Mock Zoom evidence vào `specs/006-telemedicine-consultation/tasks.md`. **Phụ thuộc** T019. **Trace** FR-001–008, NFR-001–004, SC-001–004.

**T020 — Final Required CI PASS (2026-12-08)**

- [Draft PR #26](https://github.com/duy-301205/telemedicine-ai-assistant/pull/26) · [Full-stack CI 48018070629, attempt 1](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/48018070629). Hosted Linux x64, PostgreSQL 17.9 cô lập và Chromium. Cả ba job checkout merge SHA `d504676afcc3b4e1c371bbf556b97e8233ecd604` với tree `0f9e222d16de5e2c427c4022384c0eb1d5e810d3`, trùng tree của PR head `83fd22a227b143b2ab39bd1522cc1f372d77795f`.
- Backend pytest 840 PASS, Vitest 117 PASS, Playwright 14 PASS (13 online + 1 offline readiness). Ruff lint/format, frontend lint/format/typecheck/build và diff check PASS. Luồng hội chẩn Playwright dùng Mock Zoom OAuth.
- T021 còn chờ live confidential HTTPS OAuth với identity match/mismatch và participant role 0. T022 còn chờ nghiệm thu Live Zoom trên workspace tích hợp và mobile fallback.

---

## Phase 10 — Live Zoom OAuth/Identity Checkpoint, User Acceptance & Closure

**Purpose**: Hoàn tất checkpoint bảo mật Zoom production, nghiệm thu Live Zoom trên workspace thật và đóng Feature 006 (tách biệt khỏi KPI nghiên cứu MT3).

- [ ] T021 **Codex & Người dùng · Mandatory Technical Task (Production OAuth & Zoom Identity Checkpoint)** — Thực hiện kiểm chứng live trên Zoom Marketplace General App Development qua HTTPS origin thật (`https://<test-host>/api/medical-record/consultations/zoom-oauth/callback`) với scope `user:read:user` và `user:read:zak`, host/room tổng hợp trong registry phía server: (1) xác nhận `GET /users/me` khớp identity đã bind và cấp ZAK qua `GET /users/me/zak` cho host role 1; (2) xác nhận từ chối khi Zoom user/account không khớp binding; (3) xác nhận participant role 0 không nhận ZAK; (4) ghi bằng chứng đã khử secret/token. **Prerequisite**: T020 PASS + cấu hình HTTPS General App Dev. **Failure handling**: nếu scope/identity mismatch hoặc callback lỗi, giữ nguyên chặn phát hành Zoom live và xử lý trong scope `zoom_oauth.py` trước T022. **Phụ thuộc** T020. **Trace** NFR-002, SC-002–003, Plan R7, Quickstart Checkpoint OAuth #3.

- [ ] T022 **Người dùng & Antigravity · Live Zoom Acceptance** — Thực hiện nghiệm thu Live Zoom trên workspace Telemedicine thật (đã đạt T020 & T021) theo `quickstart.md` G6: desktop Component View (camera, mic, audio/video 2 chiều, chia sẻ màn hình, không horizontal overflow, giữ nguyên viewer/Design System, cleanup khi đổi ca/unmount/logout) và kiểm chứng Meeting Link fallback trên thiết bị mobile mục tiêu (kèm đường quay về ca). Ghi riêng bằng chứng Live Zoom, tách biệt với Mock CI. **Phụ thuộc** T021. **Trace** FR-006–007, NFR-002, NFR-004, SC-003, G6.

- [ ] T023 **Người dùng** — Nghiệm thu Feature 006 (Web + Mock + Live Zoom) theo `quickstart.md` G1–G6 trên revision đã đạt CI. Ghi xác nhận nghiệm thu và phân biệt rõ automated evidence, manual Live Zoom verification và nghiên cứu KPI MT3 (`SC-005` / G7: 30 kịch bản, p95 ≤60s chưa đánh dấu đạt cho đến khi đo ở Feature 009). **Phụ thuộc** T022. **Trace** SC-001–005.

- [ ] T024 **Codex** — Cập nhật `PROJECT.md` và `specs/006-telemedicine-consultation/tasks.md` với bằng chứng closure/PR cuối cùng; đối chiếu spec/code/OpenAPI contract, revision/tree, T018–T023. Không tự merge khi chưa có phê duyệt người dùng. **Phụ thuộc** T023. **Trace** SC-001–005.

---

### Bàn giao kiểm thử tổng hợp theo quyết định người dùng (2026-12-08)

- Người dùng chấp nhận bỏ qua các bước T021–T022 còn lại để bắt đầu kiểm thử tổng hợp Feature 001–006 trên `http://localhost:5173`. Quyết định này áp dụng cho bàn giao kiểm thử local. Các checkbox kỹ thuật bên trên phản ánh bằng chứng nghiệm thu còn thiếu.
- T021 đã quan sát confidential OAuth trả kết quả đủ để tra `account_id` và `id` của Zoom host qua HTTPS loopback. Trên workspace tích hợp, người dùng tạo phiên từ báo cáo đã xác nhận, gắn phòng và mở Zoom nhúng với host role 1. Còn thiếu evidence live riêng về từ chối identity mismatch và participant role 0 không nhận ZAK. Hai trường hợp có evidence tự động từ T020.
- T022 đã quan sát Zoom Component View trong workspace và người dùng xác nhận đã thấy thanh điều khiển mic/camera. Còn thiếu evidence live về audio/video hai chiều, chia sẻ màn hình, layout ở zoom mặc định, cleanup trong phiên và Meeting Link fallback trên thiết bị mobile mục tiêu.
- Frontend và readiness tại `localhost:5173` trả 200. Docker phục vụ PostgreSQL, còn frontend Vite và backend chạy local. Zoom Mock có bằng chứng của Playwright T020. Live Zoom dùng profile HTTPS T021 riêng. T023 chờ lượt kiểm thử tổng hợp của người dùng. T024 chờ xác nhận nghiệm thu và quyết định merge. MT3 thuộc Feature 009.

## Dependencies & Execution Order

`T001 → T002 → T003 → T004 → T005 → T006 → T007 → T008 → T009 → T010 → T011 → T012 (Backend Completion Gate PASS) → T013 → T014 → T015 → T016 → T017 → T018 → T019 → T020 → T021 (Mandatory OAuth/Identity Checkpoint) → T022 → T023 → T024`.

- **Backend trước Frontend**: Toàn bộ `T001`–`T011` phải hoàn tất và vượt qua `T012` trước khi mở `T013`–`T016`.
- **Single working tree**: Hai agent thực hiện tuần tự theo từng batch trên `codex/update` để tránh xung đột file và contract.

## Proposed Batches & Workload Balance (~50:50)

| Batch | Tasks | Owner chính | Bàn giao & Cổng kiểm tra |
| --- | --- | --- | --- |
| 1 | T001–T002 | Codex | Migration `0007`, 7 bảng + audit, DTOs/OpenAPI schemas, D1–D6 & Zoom protocol |
| 2 | T003–T004 | Codex | US1 Doctor Report draft/confirm/history service, transactions & 5 API endpoints |
| 3 | T005–T006 | Antigravity | US1 Shared projection & PDF/JSON Unicode export renderer + unit tests |
| 4 | T007–T010 | Codex | Export API + US2/US3 Consultation lifecycle, outcome, Zoom OAuth/JWT/ZAK & 11 API endpoints |
| 5 | T011 | Antigravity | Mock Zoom adapter & targeted OAuth/ZAK/identity-binding/redaction tests |
| 6 | T012 | Codex | **Backend Completion Gate** (16 ops OpenAPI parity, migration, PostgreSQL, Ruff, pytest) |
| 7 | T013–T015 | Antigravity | Typed API client (16 ops), Doctor Report Editor, Consultation Workspace, Zoom Component View & Vitest |
| 8 | T016–T017 | Antigravity + Codex | Real-stack Playwright E2E (Mock Zoom) + CI workflow integration |
| 9 | T018–T020 | Reviewer, Codex, Antigravity | Independent Review, Scoped Remediation, Final Required CI |
| 10 | T021–T024 | Codex, Antigravity, Người dùng | Mandatory Live OAuth/Identity Checkpoint, Live Zoom Acceptance, User Acceptance & Closure |

- **Cân bằng effort (Codex vs Antigravity)**:
  - **Codex (~50%)**: `T001–T004`, `T007–T010`, `T012`, `T017`, `T020`, `T024` (+ phần Backend trong `T019`, `T021`).
  - **Antigravity (~50%)**: `T005–T006`, `T011`, `T013–T016` (+ phần Frontend trong `T019`, `T022`).

## Acceptance & Requirement Traceability

| Requirement / Scenario | Tasks |
| --- | --- |
| FR-001–004, A1.1–A1.4, SC-001 | T001–T007, T012–T014, T016, T020, T023 |
| FR-005, FR-008, A3.1–A3.3, SC-004 | T001–T002, T008–T009, T012–T013, T015–T016, T020, T023 |
| FR-006–007, NFR-002, NFR-004, A2.1–A2.4, SC-003 | T002, T010–T013, T015–T016, T021–T023 |
| NFR-001, NFR-003, SC-002 | T001–T012, T016, T018–T021 |
| SC-005 (MT3 Research KPI — tách riêng) | T023 (chỉ ghi nhận chưa đo; thực hiện đo ở Feature 009) |
