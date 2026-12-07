# Tasks: Report Generation

**Input** [Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Research](research.md) · [OpenAPI](contracts/report-generation.openapi.json) · [Quickstart](quickstart.md)

**Branch** `codex/update`. Một working tree, mỗi người thực hiện một batch tại một thời điểm. Codex chịu trách nhiệm Backend, AI, DB và API. Antigravity đóng góp generator Mock và export theo DTO đã khóa dưới review của Codex, rồi chủ trì frontend. Review độc lập do Reviewer thực hiện. Batch 1 T001–T003 đã hoàn tất. Batch 2 T004–T005 đã hoàn tất. Batch 3 T006–T007 và Batch 4 T008–T010 đã hoàn tất. Batch 5 T011–T012 và Batch 6 T013–T014 đã hoàn tất. T014 PASS, Batch 7 T015–T018 và T019 đã hoàn tất. T020/T021 hoàn tất với verdict GO. T022 PASS, T023/T024 DONE. PR #23 đã merge. Các batch sau theo thứ tự phụ thuộc. Checkbox ghi hoàn thành có bằng chứng.

## Phase 1 — Setup

- [X] T001 **Codex** — Cố định runtime ReportLab và font Noto Sans static TTF Regular/Bold trong `backend/pyproject.toml`, `backend/uv.lock`, `backend/app/modules/reports/assets/`. Ghi nguồn, hash, license và xác minh lock + load cả hai font từ package assets, không dùng font hệ thống hoặc tải runtime. Chạy `uv sync --locked` và smoke test font. **Phụ thuộc** không. **Trace** FR-008, SC-004, R07.

## Phase 2 — Foundation

- [X] T002 **Codex** — Tạo models, đăng ký metadata và migration sau 0004 trong `backend/app/db/report_models.py`, `backend/app/db/`, `backend/migrations/versions/`; thêm `backend/tests/test_report_models.py`. Áp dụng [data-model.md: report_versions.id, report_versions.case_id, report_versions.version, report_versions.generator_id, report_versions.generator_version, report_versions.source_fingerprint, report_versions.schema_version, report_versions.source_snapshot, report_versions.content, report_versions.created_by, report_versions.created_at](data-model.md#report_versions) và [data-model.md: report_current.case_id, report_current.report_id](data-model.md#report_current). Kiểm unique key, FK composite chéo ca, kiểu và ràng buộc, current khi reselect và migration upgrade/downgrade với PostgreSQL thử; từ chối downgrade nếu làm mất dữ liệu 005. **Phụ thuộc** T001. **Trace** FR-005, NFR-003, SC-003, A2.4, R04–R05.
- [X] T003 **Codex** — Chốt DTO snapshot/content/export và interface generator thuần trong `backend/app/modules/reports/schemas.py`, quyền đọc/ghi trong `backend/app/modules/reports/authorization.py` và contract/schema tests trong `backend/tests/test_report_contract.py`. Xác thực [data-model.md: report_versions.source_snapshot, report_versions.content, report_versions.schema_version](data-model.md#report_versions); dùng guard 002, require case trước khi phân biệt quyền thao tác, reuse khóa identity → case. Kiểm schema và helper cho DOCTOR/STAFF/ADMIN, phiên mất hiệu lực, 404 sai ca, 403 thao tác trái role trong ca nhìn thấy. Ghi interface, DTO và expected errors để Antigravity dùng. **Phụ thuộc** T002. **Trace** FR-002–003, FR-006, NFR-001, SC-001–002, A3.2, R03.

## Phase 3 — US1: Evidence aggregation và tạo bản sơ bộ

**Kiểm thử độc lập** — Dùng fixture đủ nguồn, từng nguồn riêng và cả hai không hợp lệ, kiểm đầu ra Mock, grounding và trạng thái nguồn bằng unit tests và API sau T010.

- [X] T004 [US1] **Codex** — Viết test-first cho projector và readiness/create contract trong `backend/tests/test_report_sources.py`, `backend/tests/test_report_generation_api.py`. Ghi failing assertions trước code, gồm sai ca, đủ/thiếu nguồn, trạng thái persisted thực tế và hai operation workspace/generate. Chạy lại tại T005/T010. **Phụ thuộc** T003. **Trace** FR-001, FR-003, FR-006, SC-001–002, A1.1–A1.4, R02–R03.
- [X] T005 [US1] **Codex** — Đọc nguồn 003/004 theo ca ở `backend/app/modules/reports/sources.py`; dùng [data-model.md: report_versions.source_snapshot, report_versions.source_fingerprint, report_versions.schema_version](data-model.md#report_versions) và quy tắc canonical encode. Không gọi recovery, không đưa digest nội bộ ra API. Kiểm cross-case, thay ảnh trước phân tích, trạng thái 003/004, dấu nhận diện phiên bản và khác biệt cùng nguồn/cùng generator. Chạy test nguồn T004. **Phụ thuộc** T004. **Trace** FR-001, FR-003, FR-005, NFR-001, SC-001, A1.1–A1.3, A2.1, R02, R05.
- [X] T006 [US1] **Antigravity** — Viết và chạy test-first trong `backend/tests/test_report_generator.py` cho nội dung xác định, năm nhóm, ba score, ROI, tham chiếu phù hợp, dữ liệu thiếu và checklist; ghi bằng chứng fail có ý nghĩa. **Phụ thuộc** T005 và DTO T003. **Trace** FR-002–004, SC-001, A1.1–A1.3, R06.
- [X] T007 [US1] **Antigravity** — Triển khai generator trong `backend/app/modules/reports/generator.py` theo [data-model.md: report_versions.content, report_versions.generator_id, report_versions.generator_version](data-model.md#report_versions). Dùng rule xác định, chỉ dùng nguồn hợp lệ, bỏ nhận định thiếu citation, giữ đủ ROI có căn cứ, giới hạn checklist ở chuẩn bị hội chẩn. Chạy và ghi kết quả T006. **Phụ thuộc** T006. **Trace** FR-002–004, SC-001, A1.1–A1.3, R06.

## Phase 4 — US2: Lịch sử, công bố và kiểm tra nguồn

**Kiểm thử độc lập** — Dùng bản mẫu đã lưu, hai kết nối PostgreSQL và nguồn thay đổi để kiểm stale, duplicate, reselect lịch sử, rollback và quyền trước công bố.

- [X] T008 [US2] **Codex** — Viết test-first cho giao dịch và read API trong `backend/tests/test_report_transactions.py`, `backend/tests/test_report_read_api.py`: two-connection race, lifecycle nguồn 003/004 đổi sau snapshot, membership bị thu hồi, unknown commit outcome, stale request, audit failure, lịch sử và đúng report ID. Ghi fail thực tế trước code, chạy lại T009/T010. **Phụ thuộc** T007. **Trace** FR-005–006, FR-009, NFR-001, NFR-003, SC-002–003, A1.4, A2.1–A2.4, A3.4, R03–R05.
- [X] T009 [US2] **Codex** — Triển khai capture/publish, reuse hiện hành hoặc lịch sử, read snapshot và audit trong `backend/app/modules/reports/service.py`, `backend/app/modules/audit/service.py`, `backend/app/db/auth_models.py`, `backend/migrations/versions/`, `backend/app/modules/audit/`. Kiểm [data-model.md: report_versions.source_fingerprint, report_versions.generator_id, report_versions.generator_version](data-model.md#report_versions) và [data-model.md: report_current.case_id, report_current.report_id](data-model.md#report_current) và [data-model.md: audit_logs.actor_user_id, audit_logs.action, audit_logs.outcome, audit_logs.occurred_at, audit_logs.case_id, audit_logs.report_version_id, audit_logs.reason_code](data-model.md#audit). Test session/membership, thứ tự khóa, no-op replay, lỗi đã commit nhưng mất ACK, unique race, audit rollback, missing source và pointer còn nguyên khi create fail. Chạy T008 phần giao dịch. **Phụ thuộc** T008. **Trace** FR-005–006, FR-009, NFR-001, NFR-003, SC-002–003, A1.4, A2.1–A2.4, A3.4, R03–R05.
- [X] T010 [US2] **Codex** — Gắn workspace/generate/history/detail vào FastAPI trong `backend/app/modules/reports/router.py`, `backend/app/main.py`, `backend/app/core/auth_http.py` nếu cần catalog lỗi hiện hành. Kiểm runtime với OpenAPI qua T004/T008, status 200/201/401/403/404/409/503, đọc lại workspace khi chưa rõ kết quả commit, no-store, CSRF, pagination và stale. Report cũ vẫn đọc đúng nhưng không cung cấp liên kết nguồn thay thế. Chạy lại targeted source/read/generate/transaction tests. **Phụ thuộc** T009. **Trace** FR-001, FR-005–007, FR-009, NFR-001, NFR-003, SC-001–003, A1.1–A2.4, A3.2, A3.4, R02–R05.

## Phase 5 — US3: PDF/JSON và Backend Completion Gate

**Kiểm thử độc lập** — Dùng fixture bản sơ bộ lưu sẵn để đối chiếu PDF/JSON và quyền trong API. Sau gate, kiểm workspace riêng ở T015–T018.

- [X] T011 [US3] **Antigravity** — Chuẩn bị và chạy test-first tại `backend/tests/test_report_export_renderer.py` với fixture tiếng Việt đủ dấu trên hai trang, text dài, evidence cuối trang, font thường/đậm, ký tự markup, URL và đường dẫn chỉ là text, và failure font/render. Kiểm projection chung bằng văn bản trích từ PDF so với JSON. Ghi fail có ý nghĩa trước code. **Phụ thuộc** T010 và DTO T003. **Trace** FR-008, NFR-001, NFR-003, SC-004, A3.1, R07.
- [X] T012 [US3] **Antigravity** — Triển khai projection dùng chung và renderer JSON/PDF trong `backend/app/modules/reports/export.py`. Nạp font local đã pin, escape nội dung, không resolve remote/local refs, chia trang, wrap chuỗi dài, giữ toàn bộ evidence và provenance. Chạy T011 và ghi bằng chứng Windows/Linux, kiểm render trực quan và font nhúng. Khi cần đổi thư viện/font, ghi bằng chứng và cập nhật `specs/005-report-generation/research.md` theo quy trình duyệt. **Phụ thuộc** T011. **Trace** FR-008, NFR-001, NFR-003, SC-004, A3.1, R07.
- [X] T013 [US3] **Codex** — Chuẩn bị test export API trong `backend/tests/test_report_export_api.py`, ghi fail trước phần route. Thêm endpoint trong `backend/app/modules/reports/router.py`, `backend/app/modules/reports/service.py`; kiểm trước và sau render, giữ attachment private/no-store và audit metadata. Chạy lại test 200/content type, STAFF/ADMIN/chéo ca, revoke giữa render và response, thay projection, unavailable ảnh lịch sử, reportId cũ, failure và audit cuối. **Phụ thuộc** T012. **Trace** FR-006, FR-008–009, NFR-001, NFR-003, SC-002, SC-004, A2.3, A3.1–A3.2, A3.4, R03, R05, R07.
- [X] T014 [US3] **Codex · Backend Completion Gate** — Ghi bằng chứng tại `specs/005-report-generation/tasks.md` theo `quickstart.md`. Kiểm migration, DTO, generator, source lifecycle/fingerprint, history/current, idempotency, concurrency, 5 operation, D1–D6/R03, audit, lỗi và xuất Unicode. Chạy Ruff, `uv run --locked pytest -k report` trên PostgreSQL, affected 002–004 backend regression và kiểm runtime OpenAPI; đối chiếu PDF Windows/Linux. Bàn giao revision/tree, lệnh, kết quả, contract đã chốt và findings. Frontend chỉ mở khi gate PASS. **Phụ thuộc** T013. **Trace** FR-001–009, NFR-001, NFR-003, SC-001–004, G1–G4.

## Phase 6 — US3: Frontend và integration

- [X] T015 [US3] **Antigravity** — Chuẩn bị Vitest test-first và typed client trong `frontend/src/features/reports/api.ts`, `api.test.ts`; khớp 5 operation, 409, 503 hoặc mất kết nối, đọc lại workspace khi chưa rõ kết quả commit, phiên/CSRF, history cursor và download authenticated. Ghi fail có ý nghĩa trước code và chạy lại ngay sau. **Phụ thuộc** T014 PASS. **Trace** FR-005–008, NFR-001, SC-002, SC-005, A2.2, A3.2–A3.3.
- [X] T016 [US3] **Antigravity** — Tạo workspace và kiểm test-first trong `frontend/src/features/reports/ReportWorkspace.tsx`, `workspace.test.tsx`; tích hợp `frontend/src/features/medical-record/CaseDetailPage.tsx`, `frontend/src/styles/global.css` nếu cần style riêng. Readiness, generate/regenerate, current/history/selected, stale, lỗi, export và keyboard ở desktop/390 px. Dùng request epoch cùng session/case/report/operation, kiểm A → B → A, v1 → v2, logout/revoke, race và blob cleanup. Chạy lại Vitest report. **Phụ thuộc** T015. **Trace** FR-005–008, NFR-001–003, SC-005, A2.1–A2.4, A3.1–A3.3.
- [X] T017 [US3] **Antigravity** — Điều hướng đúng trang/vùng và ảnh/attempt/ROI trong `frontend/src/features/reports/evidence.ts`, `evidence.test.ts`, `frontend/src/features/medical-record/CaseDetailPage.tsx`, `frontend/src/features/xray/XrayWorkspace.tsx` khi cần. Kiểm stale/unavailable, ảnh thay và hồi đáp cũ, giữ viewer geometry. Chạy report Vitest và affected regression 003/004. **Phụ thuộc** T016. **Trace** FR-003, FR-006–007, NFR-001–002, SC-001, SC-005, A2.3, A3.3, R05.
- [X] T018 [US3] **Antigravity** — Tạo và chạy real-stack Playwright trong `frontend/e2e/report-generation.spec.ts`, cập nhật phạm vi dự án trong `frontend/playwright.config.ts`. Kiểm ba story, đủ/thiếu nguồn, lịch sử, hướng evidence và xuất riêng tư trên desktop/390 px; chạy affected E2E 003/004. Ghi latency theo G6 và revision/tree, tách số đo Web + Mock khỏi KPI nghiên cứu. **Phụ thuộc** T017. **Trace** FR-001–009, NFR-001–003, SC-001–006, G1–G6.

## Phase 7 — Acceptance và closure

- [X] T019 **Codex** — Tích hợp test report vào required CI hiện hành tại `.github/workflows/foundation.yml`, với PostgreSQL, migration, Vitest, build và real-stack Playwright. Ghi lint/format/typecheck/build và targeted checks trên mẫu tổng hợp. **Phụ thuộc** T018. **Trace** FR-001–009, NFR-001–003, SC-001–006.
- [X] T020 **Reviewer độc lập** — Review code, OpenAPI runtime, migration, gate, 002–004 regression và traceability trong `specs/005-report-generation/tasks.md`. Ghi revision và từng finding cùng verdict thực tế. **Phụ thuộc** T019. **Trace** NFR-001–003, SC-001–006.
- [X] T021 **Codex chủ trì, Antigravity xử lý file thuộc phạm vi mình theo lượt** — Sửa root cause theo review tại `backend/app/modules/reports/` hoặc `frontend/src/features/reports/` và file được finding chỉ rõ; rerun failed tests trước rồi affected regression. Reviewer kiểm chứng đóng finding; nếu không có finding, ghi review evidence và lý do không có remediation. Ghi trong `specs/005-report-generation/tasks.md`. **Phụ thuộc** T020. **Trace** NFR-001–003, SC-001–006.
- [X] T022 **Codex** — Chạy full regression và xác minh Final Required CI trong `.github/workflows/foundation.yml`; ghi job, SHA/tree, counts, fail/skip thực tế và review revision/closure vào `specs/005-report-generation/tasks.md`. Không dùng kết quả khác tree để xác nhận code mới. **Phụ thuộc** T021. **Trace** SC-001–006.
- [X] T023 **Người dùng** — Nghiệm thu Web + Mock trên revision đã đạt CI theo `specs/005-report-generation/quickstart.md` G1–G6. Lưu xác nhận và hình thức bằng chứng trong `specs/005-report-generation/tasks.md`, phân biệt automated evidence, manual verification và KPI. **Phụ thuộc** T022. **Trace** SC-001–006.
- [X] T024 **Codex** — Chuẩn bị closure/PR evidence và cập nhật `PROJECT.md`, `specs/005-report-generation/tasks.md`. Đối chiếu spec/code/contract, revision/tree, review/CI và xác nhận T023. Quyền push/merge theo người dùng. **Phụ thuộc** T023. **Trace** SC-001–006.

## Dependencies & Execution Order

T001 → T002 → T003 → T004 → T005 → T006 → T007 → T008 → T009 → T010 → T011 → T012 → T013 → **T014 PASS** → T015 → T016 → T017 → T018 → T019 → T020 → T021 → T022 → T023 → T024.

US1 kiểm riêng nguồn và generator từ fixture; API được nghiệm thu với transaction của US2. US2 dùng snapshot/report fixture để kiểm lifecycle. US3 export từ phiên bản lưu sẵn và frontend tích hợp sau gate. MVP kiểm backend US1 bằng fixture và API trước khi mở rộng trải nghiệm người dùng. Backlog không dùng [P] vì hai agent thực hiện tuần tự trên cùng working tree, kể cả test preparation theo phase.

## Proposed batches

| Batch | Task | Owner chính | Bàn giao |
| --- | --- | --- | --- |
| 1 | T001–T003 | Codex | Lock/font/license, SQL models/migration, DTO và authorization; smoke font, PostgreSQL migration, contract/helper tests |
| 2 | T004–T005 | Codex | Source projection, tests và fixture |
| 3 | T006–T007 | Antigravity | Deterministic generator và unit tests |
| 4 | T008–T010 | Codex | Persistence, audit, API và PostgreSQL integration |
| 5 | T011–T012 | Antigravity | Shared projection, PDF/JSON renderer và portability tests |
| 6 | T013–T014 | Codex | Export authorization, toàn bộ backend và gate |
| 7 | T015–T018 | Antigravity | Workspace, Vitest, E2E và latency evidence |
| 8 | T019–T024 | Codex, Reviewer, Người dùng | CI, review, remediation, acceptance và closure |

Effort ước tính **5:5** cho Codex và Antigravity, tính theo độ nặng công việc và không gồm thời gian độc lập của Reviewer/Người dùng. Gộp các lượt bàn giao theo batch. Test-first chuẩn bị và chạy fail trước tính năng, rồi chạy lại sau triển khai. Ghi PASS dựa trên assertion thực chạy. Full regression tại acceptance/Required CI.

## Acceptance traceability

| Scenario | Task |
| --- | --- |
| A1.1, A1.2, A1.3 | T004–T007, T010, T018 |
| A1.4 | T008–T010, T018 |
| A2.1, A2.2, A2.4 | T008–T010, T016, T018 |
| A2.3 | T008, T010, T013, T017–T018 |
| A3.1 | T011–T013, T018 |
| A3.2 | T003, T010, T013, T015, T018 |
| A3.3 | T015–T018 |
| A3.4 | T008–T010, T013, T018 |

## Batch 1 evidence

- T001 DONE — ReportLab 5.1.3 khóa bằng uv. Noto Sans Regular/Bold 2.015, OFL 1.1; importlib.resources và PDF tiếng Việt nhúng font được kiểm thật. uv sync --locked đạt, pytest tests/test_report_fonts.py đạt 2/2.
- T002 DONE — Migration 0004 → 0005 và alembic current --check-heads đạt trên PostgreSQL 17.9 riêng. Test model/migration và regression Feature 003/004 đạt 23/23, gồm downgrade trống, từ chối downgrade có dữ liệu và trigger bảo vệ lịch sử.
- T003 DONE — DTO và protocol ReportGenerator/ReportRenderer đã chốt. Quyền dùng 002/D1–D6, scope ca trước kiểm DOCTOR, khóa identity → ca trước mutation. OpenAPI blob ef28400ce4c12470f3231f4edae00ca5893d5c96 giữ nguyên. test_report_contract.py đạt 24/24.
- Regression đích Batch 1 trên thay đổi được commit cùng bằng chứng này: 49 PASS, 0 FAIL, 0 SKIP. Chạy pytest với test_report_fonts.py, test_report_models.py, test_report_contract.py, test_xray_models.py và test_medical_record_schema.py. Ruff check, Ruff format --check, uv sync --locked và alembic current --check-heads đều đạt. Cảnh báo Starlette/AnyIO hiện hữu.
- Bàn giao Batch 2 T004–T005 cho Codex: dùng SourceSnapshot, SourceReadiness, GenerateRequest và authorization helper trong backend/app/modules/reports. Canonical fingerprint, đọc projector và lifecycle/transaction integration thuộc các batch sau. Chưa chạy Backend Completion Gate T014.

## Batch 2 evidence — 2026-12-07

- T004 DONE — Đã viết và chạy test nguồn trước implementation: case đầu thất bại có chủ đích do module sources chưa tồn tại. Sau T005, 12 source tests và 2 contract/authorization tests đạt. Kiểm operation IDs, payload và status theo OpenAPI ở mức tài liệu/DTO; kiểm HTTP runtime vẫn thuộc T010.
- T005 DONE — Source projector đọc hai nguồn cùng ca trong một câu SQL, giữ citation/ROI và provenance theo 003/004, không khởi động phân tích. Readiness và canonical fingerprint/token dùng DTO hiện có. Kiểm thay ảnh trước analysis, dữ liệu sai định danh, nguồn không hợp lệ, phạm vi quyền và tính ổn định token.
- PostgreSQL 17.9 riêng: 59 PASS, 0 FAIL, 0 SKIP qua pytest test_report_sources.py, test_report_generation_api.py, test_report_contract.py, test_xray_models.py và test_medical_record_schema.py. Ruff check, format check và git diff --check đạt. Một cảnh báo Starlette/AnyIO hiện hữu. OpenAPI blob ef28400ce4c12470f3231f4edae00ca5893d5c96 giữ nguyên.
- Bàn giao T006–T007 cho Antigravity: dùng SourceSnapshot và ReportGenerator → ReportContent từ schemas.py. SourceReadiness và token không phải quyết định phân quyền. Quy trình ghi/công bố, tái kiểm trong giao dịch và HTTP runtime tiếp tục ở T008–T010.

## Batch 3 evidence — 2026-12-07

- T006 DONE — Viết và chạy test-first trong `backend/tests/test_report_generator.py` (18 cases) trước khi triển khai `generator.py`: toàn bộ 18/18 test thất bại có chủ đích với `ModuleNotFoundError: No module named 'app.modules.reports.generator'`.
- T007 DONE — Triển khai `RuleBasedReportGenerator` và `DEFAULT_REPORT_GENERATOR` (`Generator(id="mock", version="1")`) trong `backend/app/modules/reports/generator.py` tuân thủ protocol `ReportGenerator`. Xử lý đủ 2 nguồn hợp lệ, từng nguồn riêng (R02), chặn khi không có nguồn hợp lệ (`NoValidSourceError` / `REPORT_NO_VALID_SOURCE`), loại bỏ dữ kiện thiếu citation sang mục thiếu/checklist `unverified`, giữ nguyên 3 điểm X-quang và ROI không áp ngưỡng lâm sàng, không phủ định lâm sàng khi thiếu dữ liệu, và giữ nhãn sơ bộ Mock AI.
- Targeted checks sau chỉnh sửa cuối: `pytest tests/test_report_generator.py -v` đạt 18/18 PASS; `pytest tests/test_report_generator.py tests/test_report_contract.py tests/test_report_generation_api.py -k "not permission and not workspace_read_projection"` đạt 36 PASS, 0 FAIL, 0 SKIP (8 test PostgreSQL không chạy do `TEST_DATABASE_URL` chưa cấu hình và Docker DB container gặp lỗi `libc.so.6: invalid ELF header` trên môi trường này). Ruff check, Ruff format check và `git diff --check` đạt. OpenAPI blob `ef28400ce4c12470f3231f4edae00ca5893d5c96` giữ nguyên.
- Bàn giao T008–T010 cho Codex: dùng `RuleBasedReportGenerator` / `DEFAULT_REPORT_GENERATOR` và `NoValidSourceError` trong `backend/app/modules/reports/generator.py` (kết hợp `schemas.py` và `sources.py`) để triển khai persistence, versioning, audit và FastAPI routes. Chưa bắt đầu Frontend trước gate T014.

## Batch 4 evidence

- T008 DONE — test_report_transactions.py và test_report_read_api.py. Test runtime OpenAPI thất bại trước implementation vì route chưa tồn tại, sau đó đạt. Test PostgreSQL bao phủ hai kết nối, stale token/pointer, extraction/analysis đổi, ảnh thay, revoke, lỗi generator/audit và mất ACK commit.
- T009 DONE — Tích hợp generator mock/1 và hai lượt khóa identity → case. Snapshot bất biến, reuse bản hiện hành/lịch sử, pointer và success audit commit cùng giao dịch. Migration 0006_report_audit thêm catalog báo cáo và ID phiên bản mà không đổi catalog HTTP 002. Upgrade từ 0005, downgrade trống, re-upgrade và chống downgrade khi có audit báo cáo đều đã kiểm.
- T010 DONE — FastAPI có bốn operation workspace, generate, history và version. Test runtime kiểm operation IDs, status, bearer, no-store, CSRF, quyền và isolation; approval blob ef28400ce4c12470f3231f4edae00ca5893d5c96 giữ nguyên. Export route thuộc T013.
- PostgreSQL 17.9 linux/amd64, image local postgres:17.9 (repo digest sha256:2a0d0fe14825b0939f78a8cad5cd4e6aa68bf94d0e5dd96e24b6d23af4315545), container riêng trên localhost 25434, không mount volume dev. Lỗi ELF cũ không tái hiện trên container mới; thiếu container lỗi để kết luận root cause. Alembic xác nhận head 0005 trước thay đổi và 0006 sau migration.
- Targeted pytest trên code của commit này: 114 PASS, 0 FAIL, 0 SKIP, 0 DESELECTED, gồm transactions, read API, models, sources, generation API, contract, generator, 003/004 schema, auth OpenAPI và audit service. Ruff check, Ruff format check, git diff --check đạt. Hai cảnh báo pytest assertion rewrite và Starlette deprecation.
- Bàn giao T011–T012 Antigravity: ReportRenderer.render(ExportProjection, format), ExportProjection = ReportDocument DTO, không tự đọc DB. T013 bổ sung kiểm tra quyền/phạm vi lần hai trước phát hành file. T014 vẫn là gate trước frontend.

## Batch 5 evidence — 2026-12-07

- T011 DONE — Viết và chạy test-first trong `backend/tests/test_report_export_renderer.py` (6 cases): toàn bộ 6/6 test thất bại có chủ đích với `ModuleNotFoundError: No module named 'app.modules.reports.export'`.
- T012 DONE — Triển khai `ReportExportRenderer`, `DEFAULT_REPORT_RENDERER` và `ReportExportError` trong `backend/app/modules/reports/export.py` theo protocol `ReportRenderer.render(ExportProjection, format)`. JSON xuất UTF-8 không escape ASCII; PDF dùng ReportLab 5.1.3 Platypus với Noto Sans Regular/Bold 2.015 từ package assets, chuẩn hóa NFC, escape XML/HTML, giữ URL/đường dẫn như text thuần, phân trang A4 và wrap chuỗi dài không overlap/clipping.
- Kiểm chứng trực quan Windows: tạo mẫu synthetic 5 trang (`44105` bytes PDF, `23810` bytes JSON) trong scratch, kiểm tra từng trang bằng `read_file` PDF xác nhận bố cục, header/footer, bảng metadata/provenance, 5 nhóm hồ sơ, 3 nhãn X-quang, evidence, tiếng Việt đủ dấu và nhúng `/FontFile2` cho cả `NotoSans-Regular` và `NotoSans-Bold`. Chưa chạy trên Linux thực tế (chờ CI ở T014/T019).
- Targeted checks sau chỉnh sửa cuối (Windows): `pytest tests/test_report_export_renderer.py tests/test_report_fonts.py tests/test_report_generator.py tests/test_report_contract.py tests/test_report_generation_api.py -k "not permission and not workspace_read_projection"` đạt 44 PASS, 0 FAIL, 0 SKIP (8 test DB bị deselected). Ruff check, Ruff format check và `git diff --check` đạt. OpenAPI blob `ef28400ce4c12470f3231f4edae00ca5893d5c96` giữ nguyên.
- Bàn giao T013–T014 cho Codex: dùng `DEFAULT_REPORT_RENDERER` / `ReportExportRenderer` và `ReportExportError` (map sang 503 `REPORT_EXPORT_FAILED`) từ `backend/app/modules/reports/export.py` với `ExportProjection` (`ReportDocument`). Chưa bắt đầu Frontend trước gate T014.

## Batch 6 evidence — 2026-12-07

- T013 DONE — Test-first export HTTP trả 404 trước khi có route. Sau triển khai, test_report_export_api.py và test_report_read_api.py đạt 10/10. PDF/JSON là attachment xác thực theo report UUID; DOCTOR có quyền ca mới được xuất. Render ngoài giao dịch, sau đó khóa identity → case để xác minh lại quyền và projection; ghi audit cùng giao dịch trước khi phát hành. Đổi projection, renderer/audit failure và mất ACK commit không trả attachment.
- T014 PASS — PostgreSQL 17.9 image đã dùng ở Batch 4, digest sha256:2a0d0fe14825b0939f78a8cad5cd4e6aa68bf94d0e5dd96e24b6d23af4315545, container test riêng dùng tmpfs trên localhost 25436. Migration 0004 → 0005 → 0006, alembic current --check-heads đạt. Bộ model/transaction test xác nhận immutable version, pointer, cross-case, rollback và safe downgrade.
- Gate Windows trên code của commit này: uv sync --locked và uv run --locked pytest -q -p no:cacheprovider toàn bộ tests/test_report_*.py cùng test_xray_models.py, test_xray_storage.py, test_medical_record_schema.py, test_private_pdf_storage.py, test_auth_openapi.py, test_audit_service.py, test_auth_audit.py và test_audit_retention.py: 158 PASS, 0 FAIL, 0 SKIP, 0 DESELECTED. Có hai cảnh báo pytest/assertion rewrite và Starlette. Ruff check, Ruff format check và diff check đạt.
- Gate Linux, cùng code, Python 3.12.16 image digest sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016, repo mount chỉ đọc. uv sync --locked và uv run --locked pytest -q -p no:cacheprovider tests/test_report_fonts.py tests/test_report_export_renderer.py: 8 PASS, 0 FAIL, 0 SKIP, 0 DESELECTED. Xác nhận font đóng gói Regular/Bold, UTF-8 JSON, Unicode PDF, nhúng font, nhiều trang và escaping. Kiểm layout trực quan Windows đã ghi ở Batch 5. Hosted CI vẫn thuộc T019.
- Đối chiếu 5 operation runtime và blob OpenAPI ef28400ce4c12470f3231f4edae00ca5893d5c96. Bàn giao T015–T018 cho Antigravity. Dùng case/report ID chính xác, cursor beforeVersion, chỉ điều hướng evidence available, tải attachment bằng request xác thực, thu hồi blob URL sau dùng. Khi gặp 409 refresh workspace/report; khi generate gặp 503 hoặc mất phản hồi, đọc current trước khi retry.

## Batch 7 evidence — 2026-12-07

- T015 DONE — Triển khai typed API client cho 5 operation trong `frontend/src/features/reports/api.ts` và kiểm thử `frontend/src/features/reports/api.test.ts` (7/7 PASS): workspace, generate kèm `X-CSRF-Protection: 1`, history cursor `beforeVersion`, get version, export PDF/JSON blob kèm kiểm tra `Content-Type` và parse filename an toàn, error formatting cho 409/503/403/404/timeout/network.
- T016 DONE — Triển khai `frontend/src/features/reports/ReportWorkspace.tsx`, `frontend/src/features/reports/workspace.test.tsx` (4/4 PASS) và style trong `frontend/src/styles/global.css`. Bao phủ readiness 6 trạng thái, không auto-generate, reconciliation khi generate gặp 503/lost-response, lịch sử & cursor pagination, stale warning, DOCTOR/STAFF permissions, thu hồi blob URL ngay sau tải, và async isolation (session/case/epoch/AbortController, A → B → A, v1 → v2, StrictMode).
- T017 DONE — Triển khai `frontend/src/features/reports/evidence.ts`, `frontend/src/features/reports/evidence.test.ts` (4/4 PASS) và tích hợp tab `Báo cáo hội chẩn` trong `frontend/src/features/medical-record/CaseDetailPage.tsx` + `requestedEvidence` trong `frontend/src/features/xray/XrayWorkspace.tsx`. Chỉ cho điều hướng khi `availability === 'available'`, xác minh document/image ID trước khi chuyển tab.
- T018 DONE — Triển khai và chạy real-stack Playwright E2E tại `frontend/e2e/report-generation.spec.ts` (cập nhật `frontend/playwright.config.ts`) trên PostgreSQL 17.9, Alembic `0006_report_audit`, FastAPI và Vite: `report-generation.spec.ts` đạt 1/1 PASS (34.8s), bao phủ đủ/thiếu nguồn, stale warning, regenerate v2, điều hướng PDF citation & X-ray ROI, lịch sử v1, tải thật JSON (`version: 1`) và PDF (`%PDF-`), mobile 390px không tràn ngang, STAFF read-only và outsider 404. Affected E2E 003/004 (`admin-onboarding.setup.ts`, `medical-record.spec.ts`, `xray-management.spec.ts`) đạt 3/3 PASS ở lượt chạy trước đó trên cùng code ứng dụng.
- Vitest (`src/features/reports/`, `src/features/xray/workspace.test.tsx`, `src/features/medical-record/cases.test.tsx`): 5 files, 20 PASS, 0 FAIL, 0 SKIP. Typecheck (`tsc --noEmit`), ESLint, Prettier (`format:check`) và `vite build` đều PASS. OpenAPI blob `ef28400ce4c12470f3231f4edae00ca5893d5c96` giữ nguyên. Số đo Web + Mock E2E tách biệt khỏi KPI nghiên cứu MT1–MT3.
- Bàn giao T019 cho Codex: tích hợp kiểm thử report (backend + frontend Vitest + `report-generation.spec.ts`) vào `.github/workflows/foundation.yml`.

## Batch 8 — T019 CI Integration — 2026-12-07

- T019 DONE. Full-stack CI hiện hành tự thu thập Report Generation. Làm rõ tên các bước backend, frontend, Playwright và dependency admin-onboarding trong foundation.yml. Giữ các lệnh chạy suite, runner, worker, retry và image pin. Hosted Final Required CI thuộc T022.
- Baseline ứng dụng d20c353845e3dac260bc9594967e229a0d110688 / tree 2293c3133c03875d5e56d9603bd3a69fad14600e. OpenAPI blob ef28400ce4c12470f3231f4edae00ca5893d5c96.
- Backend CI Ubuntu, Python 3.12.16, uv 0.13.6, uv lock --check, uv sync --locked, Ruff, Alembic upgrade/current --check-heads, Linux private storage preflight và full pytest với PostgreSQL. Local uv lock --check --offline PASS, Alembic head 0006_report_audit, 86 report tests collected. T014 Linux 8/8 trên phần renderer/fonts còn áp dụng vì code, lockfile và assets không đổi. ReportLab 5.1.3 và Noto Sans 2.015 TTF Regular/Bold cùng OFL và provenance nằm trong checkout.
- Frontend CI dùng npm ci, npm run lint/format:check/typecheck/test/build. Local lint, format, typecheck và build PASS (cảnh báo kích thước chunk Vite), Vitest list phát hiện 15 test trong src/features/reports. Bằng chứng 20 targeted Vitest của Batch 7 áp dụng cho cùng code.
- Playwright discovery theo workflow: 12 test ở backend-on, 1 test riêng khi backend-off. Project chromium gồm report-generation.spec.ts và phụ thuộc admin-onboarding. Không dùng storageState lưu sẵn: onboarding đổi mật khẩu admin trong DB mới, Report đăng nhập UI từ browser context riêng. Chạy cục bộ npm run test:e2e -- e2e/report-generation.spec.ts với dependencies mặc định: 2 PASS, 0 FAIL, 0 SKIP (onboarding rồi Report). Lượt playwright test --project=readiness --grep 'real backend stopped' với E2E_EXPECT_BACKEND_DOWN=1 đạt 1 PASS. Cài đặt hai storage roots riêng, thử hard link trước chạy; workflow tiếp tục kiểm mode 700, chạy backend-on/off riêng và dọn storage/container test.
- Preflight Docker Desktop: image CI pinned 47f917f… thoát 127 vì libc.so.6 không có magic ELF (730A0924). Image PostgreSQL 17.9 digest 2a0d0fe… đã dùng ở T014 có magic 7F454C46 và chạy sạch, được dùng riêng cho preflight T019. CI giữ nguyên digest 47f917f…; tình trạng image trên hosted runner chờ T022. Container và storage T019 dùng dữ liệu tổng hợp riêng.
- Kiểm YAML workflow (PyYAML BaseLoader), bash -n cho từng run block và start-ci-postgres.sh, git diff --check PASS. Đây là bằng chứng T019 local/preflight, không phải Independent Review hoặc Final Required CI.

### T020 Independent Review handoff

Reviewer dùng HEAD chứa T019, code Feature 005 khớp d20c353. Xem diff từ baseline trước Feature 005 f03958d, tập trung backend/report, audit/migrations, contract, frontend workspace/evidence/shared CSS, Playwright và workflow. Đối chiếu [analysis](analysis.md), G1–G6 của [quickstart](quickstart.md), bằng chứng T014/T018/T019. Các mục dưới là đích kiểm chứng độc lập.

- Evidence: citation đúng document ID và nguồn lịch sử còn truy cập. X-ray đối chiếu cả imageId và attemptId trước khi mở ROI. Kiểm regression PDF/X-ray viewer 003/004 và shared CSS.
- Frontend: cách ly response khi chuyển case, version, auth session, gồm A → B → A và v1 → v2 → v1. Kiểm cleanup blob URL, tải file thật, và đọc lại current khi mất phản hồi generate.
- Export: xác minh trường nội dung PDF của phiên bản yêu cầu, không chỉ magic bytes; đối chiếu JSON cùng projection, Unicode, font embedding, escaping và pagination.
- Backend: STAFF read-only và cưỡng chế tại API, grounding, fingerprint, immutable history/current pointer, quyền giao dịch generate/export, audit và unknown commit outcome.

### T020 Independent Review & T021 Remediation — 2026-12-07

- **T020 Verdict (trên `16f695af5161d9dcc9acdc24d5ee976a08cc6b18`)**: **CONDITIONAL GO**. Backend (Ruff + 26 targeted unit tests) và 20 targeted Vitest đạt trên `16f695af`. Phát hiện:
  - `F-005-01` (**MEDIUM, Blocking**): `resolveXrayNavigation` (`evidence.ts`) không kiểm tra `currentAnalysis.status === 'succeeded'`, và `handleNavigateXrayFromReport` (`CaseDetailPage.tsx`) chỉ gọi API Feature 004 (không trả `attemptId`) mà chưa tái xác minh `availability` qua `getReportVersion`.
  - `F-005-02` (**LOW, Non-blocking**): `handleLoadMoreHistory` (`ReportWorkspace.tsx`) thiếu epoch guard riêng khi `historyItems` bị reset bởi reload/generate.
- **T021 Remediation (`FIXED — PENDING INDEPENDENT REVERIFICATION`)**:
  - `F-005-01`: Cập nhật `resolveXrayNavigation` trong `frontend/src/features/reports/evidence.ts` bắt buộc `currentAnalysis?.status === 'succeeded'`; cập nhật `ReportWorkspace.tsx` truyền `ReportNavigationContext` (`reportId`, `version`) cùng async guard; cập nhật `handleNavigateXrayFromReport` trong `CaseDetailPage.tsx` gọi lại `getReportVersion` để tái xác minh `availability === 'available'`, `imageId`, `attemptId`, `label` trên server và bảo vệ `navEpochRef`/`caseId`/`sessionId` trước khi gọi API Feature 004 và chuyển tab.
  - `F-005-02`: Thêm `historyEpochRef` và `loadMoreInFlightRef` trong `ReportWorkspace.tsx`, tăng epoch khi đổi `contextKey` hoặc reset `historyItems` (reload, generate/regenerate, reconciliation) để bỏ qua phản hồi/lỗi phân trang cũ và tránh reset nhầm loading.
- **T021 Final Remediation (`F-005-01 FIXED — PENDING INDEPENDENT REVERIFICATION`, `F-005-02 CLOSED`)**:
  - Đồng bộ hủy điều hướng bất đồng bộ giữa `CaseDetailPage.tsx` và `ReportWorkspace.tsx`: thêm `mountedRef`, `invalidateReportNavigation` (`onReportContextChange`) và guard `activeTab !== 'report'` trong `CaseDetailPage.tsx`; `ReportWorkspace.tsx` gọi `onReportContextChange?.()` ngay khi bắt đầu `handleSelectVersion`, `loadWorkspaceAndReport`, `handleGenerate`, đổi `contextKey` và unmount để hủy side-effect `setActiveXrayEvidence`/`setTabState` và `403`/`404` từ operation cũ.
  - Regression & static checks trên code mới: `reports/` + `xray/workspace.test.tsx` + `medical-record/cases.test.tsx` đạt **25/25 PASS** (gồm test `CaseDetailPage` cho `v2 -> v1` trước khi `v1` tải xong, rời/quay lại tab, click liên tiếp, stale 404 và unmount); `citation.test.tsx` (timeout mặc định 5000ms) đạt **4/4 PASS** (4481ms); `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm run build` và `git diff --check` đều **PASS**.
- **T021 Final Scoped Independent Reverification (`GO` trên remediation SHA `f2b3cfe48d5d7f40a4c085776e40dababa3ba920` / tree `b816185e68b22d73c6c7d790cb108edf7717d4dd`)**:
  - `F-005-01`: **CLOSED**. Xác minh `onReportContextChange`, `mountedRef` (tương thích StrictMode), `navEpochRef` và `isStaleNav()` vô hiệu hóa side-effect chuyển tab và `handleCaseLostAccess` ngay khi đổi version, reload/generate, rời tab, đổi case/session, unmount hoặc bấm điều hướng mới; không ảnh hưởng PDF citation, `F-005-02`, Backend hay OpenAPI (`ef28400ce4c12470f3231f4edae00ca5893d5c96`).
  - `F-005-02`: **CLOSED** (giữ nguyên từ lượt trước, không regression).
  - Bằng chứng thực thi trên `f2b3cfe`: 25/25 targeted Vitest PASS, 4/4 `citation.test.tsx` (timeout mặc định) PASS, 4/4 real-stack Playwright PASS (lưu ý: môi trường E2E local dùng `postgres:17-bookworm`; việc kiểm chứng trên image PostgreSQL 17.9 pinned của CI thuộc T022), `typecheck`/`lint`/`format:check`/`build`/`git diff --check` PASS.
  - Sẵn sàng bàn giao **Codex** thực hiện **T022 Final Required CI**.

## T022 Final Required CI — 2026-12-07

- [Draft PR #23](https://github.com/duy-301205/telemedicine-ai-assistant/pull/23), base dcfcf07d76ab280b1e5f93dd1e761ce987d82cc3. Independent Review GO tại f2b3cfe; F-005-01 và F-005-02 CLOSED. 7e23eee chỉ ghi tài liệu review. 72251c6 chỉ sửa 5 tệp test hồi quy, giữ nguyên code sản phẩm và OpenAPI blob ef28400ce4c12470f3231f4edae00ca5893d5c96.
- Run 47776892895: Frontend và Playwright pass, Backend có 772 PASS, 5 FAIL vì test Feature 002/004 dùng ORM mới với schema lịch sử và test Feature 003 đếm nhầm route báo cáo. Sửa phạm vi truy vấn audit/route của các test, giữ assertions nghiệp vụ. Targeted PostgreSQL 17.9 sau sửa: 7 PASS gồm 5 lỗi ban đầu và 2 regression Feature 005. Ruff và diff check đạt.
- [Final Full-stack CI 47777710816](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47777710816) SUCCESS, attempt 1. PR head 72251c6298fe307d36bc6408aa25e43c80f9767a. Cả 3 job checkout synthetic merge a08c29c7ad07f5a54110d2abce86165c2e48b42e và ghi tree 82ff49d1e6fd810029c7ba6b55de4ccf8ce154c9, trùng PR head.
- [Backend 146488864131](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47777710816/job/146488864131) 777 PASS, 0 FAIL, 0 SKIP. Python 3.12.16, uv lock/sync, Ruff check/format, PostgreSQL 17.9 digest sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641 và Alembic 0006_report_audit đạt. Digest chạy trên hosted Linux. Renderer 6 và font 2 nằm trong full pytest, dùng ReportLab 5.1.3 và Noto Sans 2.015. Linux private-storage step đạt riêng 3 test trùng tập full pytest.
- [Frontend 146488864256](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47777710816/job/146488864256) 106 PASS trong 15 file, 0 FAIL, 0 SKIP. npm ci, ESLint, Prettier, typecheck và build đạt. Vite cảnh báo chunk size.
- [Playwright 146488863789](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47777710816/job/146488863789) 13 PASS, 0 FAIL, 0 SKIP. 12 backend-on gồm onboarding và Report E2E, 1 readiness backend-off. Private storage mode 700, hard links và cleanup đạt trên hosted Linux.
- Tổng 896 PASS (777 + 106 + 13), không cộng thêm Linux private-storage step trùng. GitHub REST trả Branch not protected và không có ruleset hiệu lực cho main, ba job là gate theo policy dự án.
- Evidence cục bộ này chỉ đổi PROJECT.md và tasks.md sau CI. Revision nghiệm thu T023 là PR head 72251c6 / tree 82ff49d…; commit bằng chứng cục bộ chưa được run này kiểm thử trực tiếp. T023/T024 chưa đóng tại thời điểm ghi bằng chứng CI. Nghiệm thu Web + Mock theo quickstart G1–G6; KPI MT1–MT3 cần đánh giá nghiên cứu riêng.

### Xác minh merge Feature 005 — 2026-12-07

- GitHub ghi nhận PR #23 MERGED tại 9a22f94dc2bfecb31eda36a935d275c05b789d9d lúc 15:21 UTC+7. Hai parent là dcfcf07d76ab280b1e5f93dd1e761ce987d82cc3 và 72251c6298fe307d36bc6408aa25e43c80f9767a. Tree 82ff49d1e6fd810029c7ba6b55de4ccf8ce154c9 trùng tree Required CI. Bằng chứng cục bộ tại 421b55a được giữ riêng.
- T023 DONE — Người dùng xác nhận nghiệm thu Web + Mock theo bằng chứng tự động G1–G6, Required CI 47777710816 và Independent Review GO trên 72251c6298fe307d36bc6408aa25e43c80f9767a. F-005-01/F-005-02 CLOSED. Phạm vi xác nhận là automated evidence. Kiểm thử thủ công và KPI nghiên cứu chưa được xác nhận.
- T024 DONE — Đối chiếu spec/code/contract với revision và tree đã nghiệm thu, CI checkout a08c29c7ad07f5a54110d2abce86165c2e48b42e và merge nêu trên. PROJECT.md ghi COMPLETE. Giữ commit bằng chứng 421b55a. Phiên closure cập nhật tài liệu dựa trên kết quả đã có.
