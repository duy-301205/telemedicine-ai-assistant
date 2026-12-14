# 007 · Tasks

Batch 0 là bộ tài liệu dự thảo này. 13/12/2026 · Người dùng duyệt có điều kiện và giao T001–T003, Ready theo phụ thuộc. Các batch sau chưa mở. Sau khi người dùng duyệt spec, plan, dependency, migration và contract, chỉ mở task được giao đủ phụ thuộc. Codex quản lý trạng thái và ghi bằng chứng theo quickstart G4. Mặc định tuần tự theo ID, trừ nhánh [P] được ghi rõ. Đường dẫn extraction/ tương đối backend/app/modules/, real_ai/ nằm trong extraction/, tests/ tương đối backend/. Mỗi task code phải thêm và chạy test liên quan cùng batch.

## Batch 1 · Setup và nền tảng US1 · Codex

- [x] T001 Kiểm pdfplumber, license, resolve Python 3.12 và pin theo research.md trong backend/pyproject.toml, backend/uv.lock. Kiểm sync locked Windows/Linux, Mock khởi động không key. FR01, FR02.
- [x] T002 [P] Sau duyệt, độc lập T001, bảo vệ datasets và experiments trong .gitignore, viết research/medical_record/README.md theo research.md. Người dùng chuẩn bị mẫu và GT, chuyên gia rà nhãn trước đánh giá. Kiểm git check-ignore, fixtures được duyệt, tách split. FR05, NFR01, SC4.
- [x] T003 [US1] Sau T001, thêm test trước trong tests/test_real_ai.py và parser real_ai/{document_schema,pdf_parser}.py (Index trong ParsedDocument, grounding.py ở T006) theo plan P1, data-model.md D1 Document.pages, Page.blocks, Block.id, Block.text, Block.spans, Block.origins, Index.blocks, ParsedDocument.index. G1 parser, xác minh ID ổn định và một lần parse. FR01, FR04.

### Bằng chứng Batch 1 · 13/12/2026

codex/update tại acb5b4dacd7d07450ea23c56788cd805e453ab59 cộng thay đổi working tree chưa commit. Scoped Analyze và prerequisite 007 đạt. 006 vẫn mở T021–024.

- T001 · Python 3.12.16, uv 0.13.6. uv lock --check, uv pip check, uv sync --locked (Windows) và uv sync --locked --no-build (Docker Linux python:3.12-slim) đạt. pdfplumber 0.11.11 và pdfminer-six 20260107 (MIT), cryptography 51.0.1 (Apache-2.0 hoặc BSD-3-Clause), pypdfium2 5.15.2 (BSD-3-Clause, Apache-2.0 và notices phụ thuộc cần giữ khi phân phối). Import app.main và provider mặc định Mock hoạt động.
- T002 · git check-ignore -v xác nhận datasets/development, datasets/test, experiments và manifest.local.json bị loại. Chỉ hướng dẫn đăng ký, T004 mới thực thi allowlist. Dữ liệu nghiên cứu và nhãn chuyên gia chưa có.
- T003 · Từ backend, uv run --locked ruff check --no-cache app/modules/extraction/real_ai tests/test_real_ai.py và uv run --locked ruff format --check app/modules/extraction/real_ai tests/test_real_ai.py đạt. Đã sửa vị trí assertion khoảng trắng sau dấu phẩy, chạy lại test lỗi đạt. Container cần mount chỉ đọc hai contract 003 và 006 để collect.
- `uv run --locked pytest -q tests/test_real_ai.py tests/test_private_pdf_storage.py tests/test_medical_extraction.py::test_runtime_fixtures_cover_all_groups_and_match_pdf_sources --tb=short` đạt 27/27 trên từng hệ Windows và Linux. Một cảnh báo deprecation Starlette/AnyIO mỗi hệ. Chưa chạy full CI, Web, DB, Gemini hoặc đo KPI.

Trích xuất thật từ parse_pdf(pdf(history, medicines)) trong tests/test_real_ai.py. first_glyph là source_spans(0, 1) của P1-B002. Đây là dữ liệu tổng hợp chỉ dùng kiểm thử parser.

~~~json
{"pages":2,"blocks":13,"sample":[{"id":"P1-B002","page":1,"kind":"line","text":"Ho khan,  khó thở","normalized":"Ho khan, khó thở","heading_id":"P1-B001","paragraph":1},{"id":"P2-B004","page":2,"kind":"cell","text":"Amlodipine","normalized":"Amlodipine","table":1,"row":2,"column":1},{"id":"P2-B005","page":2,"kind":"cell","text":"5 mg","normalized":"5 mg","table":1,"row":2,"column":2},{"id":"P2-B006","page":2,"kind":"cell","text":"Đang dùng","normalized":"Đang dùng","table":1,"row":2,"column":3}],"first_glyph":{"start":0,"end":1,"rect":{"left":0.1,"top":0.14303200000000005,"right":0.12222999999999999,"bottom":0.16703200000000004}}}
~~~

## Batch 2 · US1 gọi mô hình · Codex

- [x] T004 [US1] Kiểm và khóa SDK, xác minh model và Structured Output theo P2. Kiểm manifest chung cho CLI/Web. Cấu hình backend/app/core/extraction_config.py, .env.example và Compose nếu thiếu truyền env. Test P2 với Mock, thiếu key, digest ngoài danh sách, logs và tắt live trong CI. NFR01.
- [x] T005 [US1] Test SDK giả, tạo real_ai/{gemini_provider,extraction_schema}.py và prompts/extraction_v1.txt theo data-model.md D2 Response.groups, Group.status, Group.items, Item.value, Item.assertion, Item.context, Item.evidence. G1 gemini, xác minh request hai trang, injection, schema strict và lỗi HTTP. FR02, FR03, NFR01, NFR02.

### Bằng chứng Batch 2 · 14/12/2026

- Baseline 5b4ea09 trên codex/update, working tree ban đầu sạch. Prerequisite và checklist 007 đạt.
- T004 · google-genai 3.9.0 đã khóa trong pyproject.toml và uv.lock. uv lock --check, uv sync --locked và uv pip check đạt trên Windows/Python 3.12.16. Compose hiện chỉ chạy PostgreSQL. Truy vấn metadata Gemini bằng khóa môi trường xác nhận models/gemini-3.8-flash có generateContent. Truy vấn chỉ gửi tên model.
- T005 · Client async được tạo sau kiểm manifest. Dùng SDK thật với MockTransport để kiểm request hai trang, schema, token xác thực giả, lỗi HTTP/transport, một lượt gửi và timeout. ID ngoài Index bị từ chối. T006 sẽ xác minh quote và tọa độ. T007 điều phối retry, deadline chung và hợp nhất kết quả. T009 kiểm tra phát sinh đầu ra thật với hồ sơ đã duyệt.
- Ruff lint và format check đạt cho app/core/extraction_config.py, real_ai/{gemini_provider,extraction_schema}.py và tests/test_gemini_extraction.py.
- `python -m pytest -p no:cacheprovider --basetemp <writable-temp> -q tests/test_gemini_extraction.py tests/test_real_ai.py tests/test_private_pdf_storage.py tests/test_medical_extraction.py::test_runtime_fixtures_cover_all_groups_and_match_pdf_sources --tb=short` chạy từ backend bằng Python của .venv. 54/54 đạt, gồm 27 test mới và 27 regression. Một cảnh báo deprecation có sẵn từ Starlette/AnyIO.

## Batch 3 · US1 xác minh độc lập · Codex

- [x] T006 [US1] Viết test G1 grounding và real_ai/{grounding,validation}.py theo P1–2 và data-model.md D2 Grounded.groups, Citation.document_id, Citation.page, Citation.rect, Citation.source_text. Đối chiếu vùng mẫu, phủ định, trùng, mâu thuẫn và ca bị từ chối. Chuyên gia rà quy tắc trước G1. FR03, FR04.
- [x] T007 [US1] Điều phối real_ai/pipeline.py với clock và SDK giả theo P2, contracts/extraction.md. G1 pipeline kiểm deadline, retry gộp, merge, từ chối toàn phần, log và không fallback. FR02, FR03, FR04, NFR01, NFR02.
- [x] T008 [US1] Sau T002 và T007, thêm research/medical_record/scripts/run_extraction.py dùng cùng pipeline, test CLI không DB/Web, JSON và mã thoát theo contract. FR05.
- [ ] T009 [US1] Codex và người dùng chạy G1 smoke theo quickstart.md, ghi bằng chứng an toàn trong tasks.md. Chỉ qua Milestone A khi SC1 đủ bằng chứng thật.

### Bằng chứng Batch 3 · 14/12/2026

- Checkpoint Batch 2: `72a0847ea6f7d6ac3432bd0c1142a08db92ae079` trên codex/update. Chỉ gồm 10 tệp đã rà soát. Prerequisites và checklist 007 đạt. 006 vẫn mở T021–T024.
- T006 · Grounding khớp exact rồi NFC và khoảng trắng, từ chối quote mơ hồ, kiểm span và tọa độ viewport. Bảo toàn từng citation. Nhóm có nhiều vùng được ghi cờ single_citation_eligible=false. Quy tắc ngữ nghĩa theo nguồn từ chối phủ định bị lược, thuốc thiếu bằng chứng đang dùng, liều khác hàng, nhầm tiền sử gia đình hoặc nhầm ngày xét nghiệm. Xác nhận chuyên gia còn chờ trước G1 live.
- T007 · Parse một lần. Một request thông thường, tối đa một retry trong ngân sách monotonic. Retry nhóm hỏng giữ nhóm đã qua kiểm và kiểm lại toàn bộ. Từ chối kết quả toàn phần nếu còn lỗi, gồm cả trường hợp đổi nhận định lỗi sang not_mentioned. HTTP 429 chỉ đủ điều kiện retry nếu có ErrorInfo RATE_LIMIT_EXCEEDED và không kèm QuotaFailure. Tôn trọng Retry-After dạng delta-seconds và thời gian còn lại. Các định dạng Retry-After khác được xử lý bảo thủ.
- T008 · CLI dùng pipeline chung. Kiểm module entry point bằng uv trên Windows, cấu hình PATH theo quickstart. JSON từ bài kiểm thử HTTP giả trên PDF hai trang chứa năm nhóm và citation. Canary gồm Không sốt (P1), hen (P2), Amlodipine 5 mg đang dùng (P2), Không dị ứng Penicillin (P2), Xét nghiệm 02/12 (P2). Một request giả, 172 ms ở lượt này. Không dùng số liệu này để đo Gemini.
- Kiểm thử từ backend bằng Python .venv: `python -m pytest -p no:cacheprovider --basetemp <writable-temp> -q tests/test_grounded_pipeline.py tests/test_gemini_extraction.py tests/test_real_ai.py tests/test_private_pdf_storage.py tests/test_medical_extraction.py::test_runtime_fixtures_cover_all_groups_and_match_pdf_sources --tb=short`. **80/80 PASS**, gồm 26 ca Batch 3 và 54 ca hồi quy. Ruff lint/format, uv lock --check và uv pip check đạt. Một cảnh báo deprecation Starlette/AnyIO.
- T009 · **BLOCKED**. Chưa có manifest đã cấu hình. Cuối phiên phát hiện HS001_Benh_an_gia_lap_MT1.pdf (SHA-256 4780e2288185f351b42b1e1e40ebe0bea09ca63073a6db3437bf24d31d3b57c7). Kiểm tra cục bộ báo Ambiguous columns or overlapping text tại trang 1 do khoảng cách ngang lớn ngoài bảng, vượt phạm vi parser một cột. Chưa gửi request inference thật. Chờ PDF tổng hợp, digest được duyệt trong manifest, rà soát quy tắc và ground truth để đối chiếu. Milestone A **PARTIAL**. T010 phụ thuộc T009.


### Remediation T009 · 14/12/2026

- HS001 được người dùng xác nhận là PDF tổng hợp và duyệt gửi Gemini. 64.950 byte, hai trang chữ, SHA-256 4780e2288185f351b42b1e1e40ebe0bea09ca63073a6db3437bf24d31d3b57c7. Manifest cục bộ có một hồ sơ được duyệt, PDF và đầu ra đã được git check-ignore xác nhận.
- Parser pdf-layout-v2 tách mã hồ sơ và số trang ở lề đầu/cuối, nhận diện cặp nhãn–giá trị rõ ràng, giữ giới hạn bố cục nhiều cột và bảng không đường kẻ. HS001 tạo 38 block trang 1 và 33 block trang 2. 19 vùng nguồn ground truth khớp đoạn văn khi đọc lại tọa độ bằng PDFium. Đây là kiểm tra cục bộ, chưa đo citation Gemini.
- Remediation cấu hình chấp nhận dấu chấm trong model ID và hỗ trợ tùy chọn GEMINI_THINKING_LEVEL cho model có tính năng này. Test request qua SDK xác minh tham số thực sự được gửi.
- Từ backend chạy cùng bộ pytest Batch 3 với .venv và --basetemp trong workspace ghi được. 84/84 PASS. Ruff check và format check cho cấu hình, parser, provider, pipeline và test liên quan đều đạt. Một cảnh báo deprecation Starlette/AnyIO.
- CLI dừng preflight với EXTRACTION_CONFIG trước khi sửa model ID, không gửi request. Lượt live 1 dùng gemini-3.8-flash, extraction_v2, timeout 30 giây, kết thúc EXTRACTION_TIMEOUT sau 29.578 ms. Lượt live 2 dùng cùng model và prompt với thinking low, timeout nghiên cứu 45 giây, kết thúc EXTRACTION_UNAVAILABLE sau 3.625 ms. Mỗi lượt thực hiện một request, không retry tự động. Cả hai không có JSON, token usage hoặc metadata model trả về.
- Bằng chứng cục bộ nằm trong research/medical_record/experiments/HS001 gồm ground truth, kiểm tra tọa độ, hai log inference, log preflight, metadata và báo cáo đối chiếu. Cần một lượt live được duyệt thêm khi Gemini/transport ổn định, với đủ năm nhóm và nguồn để đánh giá. T009 chưa DONE, Milestone A PARTIAL, T010 vẫn chờ.

## Batch 4 · US2 tích hợp · Codex

- [ ] T010 [US2] Sau T009, cập nhật specs/003-medical-record/contracts/medical-record.openapi.json theo delta đã duyệt và thêm test contract trước trong tests/test_medical_extraction_contract.py. Ghi nhận test mới chưa đạt cho tới T013. FR06, FR07.
- [ ] T011 [US2] Sửa backend/app/db/medical_record_models.py, backend/migrations/versions/ và tests/test_medical_extraction.py theo data-model.md D3 Extraction.source, Extraction.status, Extraction.groups, Extraction.error_code, Extraction.updated_at, Extraction.pipeline_key, Extraction.metadata_json, Extraction.last_attempt. Kiểm upgrade, CHECK, bảo toàn Mock và chặn downgrade mất dữ liệu. FR06, FR07.
- [ ] T012 [US2] Tích hợp extraction/{provider,service}.py với factory và adapter D2, kiểm bytes và validated result từng provider, regression fixture trong tests/test_medical_extraction.py. FR04, FR06.
- [ ] T013 [US2] Hoàn thiện extraction/{router,service}.py theo P3 và contract, test API/DB race, cache, mất quyền, không giữ transaction, lỗi và activity ở G2, chạy lại T010. FR06, FR07, NFR01, NFR02.
- [ ] T014 [US2] Cập nhật backend/app/modules/reports/sources.py theo P3, test tests/test_report_sources.py, tests/test_report_generation_api.py và tests/test_doctor_report_transactions.py cho nguồn hỗn hợp, stale và phiên bản 006. FR07.
- [ ] T015 [US2] Backend Completion Gate G2. Chốt OpenAPI, ghi revision, lệnh và kết quả vào tasks.md. Chỉ giao Antigravity khi SC2 đạt.

## Batch 5 · US3 Web · Antigravity sau T015

- [ ] T016 [US3] Cập nhật frontend/src/features/medical-record/{apiClient.ts,StructuredRecordPanel.tsx} và test theo contract. Kiểm hiển thị provenance, stale và last_attempt theo contract, nguồn báo cáo tại frontend/src/features/reports/ReportWorkspace.tsx, dữ liệu cũ, lỗi và thu hồi quyền. FR06, FR08, NFR01.
- [ ] T017 [US3] Kiểm frontend/src/features/medical-record/{PdfViewer.tsx,citation.test.tsx}, bổ sung frontend/e2e/medical-record.spec.ts. Chạy G3 gồm Web thật riêng với người dùng. FR04, FR08, SC3.

## Batch 6 · Kiểm duyệt và nghiệm thu

- [ ] T018 Independent Reviewer rà diff backend/, frontend/, contract và bằng chứng G1–3 theo Constitution. Owner xử lý findings, chạy affected regression và reviewer kiểm lại. SC1, SC2, SC3.
- [ ] T019 Codex và Antigravity chạy G4 theo .github/workflows/foundation.yml, đối chiếu SHA/tree, ghi tasks.md. Người dùng nghiệm thu Functional MVP. Tách SC4 và Zoom live 006, không tự merge.
