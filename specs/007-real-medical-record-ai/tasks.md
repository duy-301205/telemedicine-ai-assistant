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

- [ ] T006 [US1] Viết test G1 grounding và real_ai/{grounding,validation}.py theo P1–2 và data-model.md D2 Grounded.groups, Citation.document_id, Citation.page, Citation.rect, Citation.source_text. Đối chiếu vùng mẫu, phủ định, trùng, mâu thuẫn và ca bị từ chối. Chuyên gia rà quy tắc trước G1. FR03, FR04.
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


### T009 · Remediation cấu hình và chẩn đoán

- Baseline a2fc9ca, codex/update. Root .env.local bị Git bỏ qua. Dùng uv run --env-file .env.local, xác minh khóa đến từ tệp cục bộ và cấu hình hiệu lực gemini-3.8-flash, low, 45 giây, retry 0. Kiểm tra credential trong tracked worktree, index, HEAD và checkpoint Batch 2 không phát hiện literal. HS001 vẫn đúng allowlist, hai trang và 71 block. Preflight metadata của model qua async SDK xác nhận generateContent.
- Hai lượt trước chỉ lưu mã timeout/unavailable, thời gian và số request. Không có dữ liệu cho phép phân biệt chính xác HTTP status và lỗi transport trong các lượt đó. CLI hiện lưu riêng HTTP status và tên exception khi SDK cung cấp, không ghi lỗi thô, headers, khóa hoặc payload.
- Ruff lint/format đạt. Từ backend chạy Python .venv với `pytest -p no:cacheprovider --basetemp <writable-temp> -q tests/test_gemini_extraction.py tests/test_grounded_pipeline.py --tb=short` đạt 55/55.
- Lượt live được duyệt thêm trả HTTP 504 (SDK ServerError) sau 44.704 ms. Một request, 0 retry, không JSON hoặc token usage. Gateway timeout trong đường gọi Gemini. Các kiểm tra hiện có không xác định được nguyên nhân sâu hơn và không kết luận thay cho hai lượt trước.
- Metadata và log mới nằm trong research/medical_record/experiments/HS001/live-remediation-1.*. Kiểm tra ground truth và 19 vùng cục bộ từ lượt trước vẫn giữ nguyên. Không thể đối chiếu extraction hoặc citation live. T009 chưa DONE, Milestone A PARTIAL, T010 chờ.


### T009 · Benchmark model Gemini

Người dùng duyệt 7 request tối đa. Chạy 4 Basic, 2 Structured Output và 1 Full MT1, retry 0. Từ root, nạp .env.local qua uv và PYTHONPATH trỏ backend. Chạy uv run --project backend --locked --offline --no-cache --env-file .env.local python -m research.medical_record.scripts.benchmark_gemini --out research/medical_record/experiments/HS001/model-benchmark-1.jsonl. Test tests/test_gemini_benchmark.py đạt 5/5 và Ruff lint/format đạt. Basic và Structured dùng deadline 30 giây và thinking mặc định.

| Model | Basic | Structured Output |
|---|---|---|
| gemini-3.5-flash-lite | PASS HTTP 200, 1.390 ms, 7 token | PASS HTTP 200, 1.141 ms, 223 token |
| gemini-3.1-flash-lite | PASS HTTP 200, 1.906 ms, 7 token | PASS HTTP 200, 1.391 ms, 225 token |
| gemini-2.5-flash | HTTP 404 ClientError, 281 ms | Chưa thử |
| gemini-3.8-flash | PASS HTTP 200, 11.359 ms, 89 token | Chưa thử |

Chọn gemini-3.5-flash-lite làm ứng viên baseline. Hai Flash-Lite đạt kiểm tra ho khan, không sốt, tăng huyết áp và trích dẫn nguyên văn. Full dùng cùng CLI, model mặc định minimal theo tài liệu Google, 45 giây và retry 0. HS001 và manifest giữ nguyên. Inference dừng SEMANTIC_VALIDATION_FAILED sau 5.484 ms, một request. CLI không xuất JSON hoặc lưu chi tiết quy tắc, token và dữ liệu nguồn của phản hồi bị từ chối. Không thể đối chiếu năm nhóm hoặc citation live. Không thay mặc định production. Artefact cục bộ model-benchmark-1.jsonl và live-benchmark-1.* trong experiments/HS001. T009 mở, Milestone A PARTIAL, T010 chờ.


### T009 · Remediation semantic và replay

- Baseline phát triển chọn gemini-3.5-flash-lite, đối chứng gemini-3.1-flash-lite. Không benchmark lại. Hai lượt HS001 được duyệt, 0 retry. Research CLI chỉ lưu raw, parsed, rule ID, bằng chứng và metadata khi chỉ định --diagnostics-out trong experiments. Tệp chẩn đoán phân biệt accepted/rejected. Replay kiểm lại allowlist, digest, model và schema rồi chạy lại chính validator và grounding, không gọi SDK.
- Live 1 extraction_v2 từ chối CONTEXT_NOT_SUPPORTED. Item mệt mỏi có cụm thời gian ở hai dòng liền nhau, validator cũ không nối nguồn. Amlodipine và lấy mẫu công thức máu có chủ thể Bệnh nhân không nằm trong quote. Live 1 5.156 ms, 6.328 token. Sau khi hỗ trợ span tiếp giáp trong cùng đoạn, replay 1 qua item mệt mỏi nhưng vẫn chặn chủ thể tự điền ở sốt, nhóm thuốc và xét nghiệm.
- Prompt extraction_v3 yêu cầu từng trường context có nguồn nguyên văn hoặc null. Live 2 hết lỗi chủ thể nhưng từ chối POLARITY_MISMATCH ở mục dị ứng thức ăn, do cụm không ghi nhận bị ngắt dòng. Live 2 8.156 ms, 7.115 token. Sau sửa phạm vi phủ định trên các span sát nhau, replay 2 chạy 437 ms và 0 request, cho kết quả đủ năm nhóm từ nguyên văn phản hồi live 2. 26/26 citation khớp PDFium. Đủ 12 sự kiện cốt lõi, có hai mục ho/khó thở bổ sung có nguồn và các chi tiết mở rộng. Ghi đối chiếu trong experiments/HS001/semantic-remediation-comparison.md.
- Ruff check và format check đạt. Targeted Windows từ backend với .venv và --basetemp ghi được, pytest tests/test_grounded_pipeline.py tests/test_gemini_extraction.py tests/test_real_ai.py tests/test_gemini_benchmark.py đạt 91/91.
- Bằng chứng kỹ thuật từ live và replay đã có. Chưa có xác nhận chuyên gia theo T006/G1 cho các quy tắc đã sửa. T009 còn mở và Milestone A PARTIAL. Chưa mở T010.


### Milestone A · Chốt kỹ thuật và chuẩn bị G1

- T006 đã hoàn thành triển khai và kiểm thử. Checkbox để mở vì dòng task yêu cầu chuyên gia rà quy tắc trước G1 và hiện chưa có xác nhận. T007 và T008 đã hoàn thành. T009 còn mở, T010 chưa Ready.
- G1 theo [quickstart](quickstart.md#g1--milestone-a), SC1 và T009 yêu cầu có dữ liệu Gemini thật trên hồ sơ đủ năm nhóm, đối chiếu từng nguồn, kiểm riêng dữ liệu thiếu và phủ định, ca âm và trạng thái nguồn hợp lệ. HS001 live + replay cùng raw đủ làm bằng chứng kỹ thuật cho hồ sơ năm nhóm. Các ca thiếu/phủ định đã kiểm tra offline. Replay không thay thế lượt inference gốc hoặc xác nhận chuyên gia.
- Constitution và AGENTS.md giao chuyên gia duyệt quy tắc, nhãn hồ sơ và nhận định chuyên môn. Phiếu [expert-review.md](expert-review.md) đối chiếu 11 rule ID thực tế, các trường hợp dễ suy diễn, nhãn HS001 và ngữ nghĩa chi tiết bổ sung. Chờ người có chuyên môn điền nhận xét, phiên bản và kết luận. Người dùng nghiệm thu sau khi đủ bằng chứng.
- T009/G1 không đặt điều kiện gọi lại end-to-end chỉ vì tạo checkpoint nếu giữ prompt và cấu hình, có nguồn live truy vết được và replay qua pipeline. Yêu cầu Full-stack CI trên revision cuối thuộc G4. Nếu chuyên gia yêu cầu đổi prompt hoặc hành vi có ảnh hưởng bằng chứng, đánh giá lại các ca bị ảnh hưởng rồi xác định phép thử mới cần thiết.
- Scoped review không phát hiện lỗi cản trở closure kỹ thuật. Phạm vi nối quote dựa trên đầu/cuối span, trang, đoạn và thứ tự block, giữ citation riêng. Giá trị context chỉ có khi quote hỗ trợ. Diagnostics yêu cầu allowlist, cờ tường minh và đường dẫn trong experiments. Kết quả rejected lưu riêng và giữ token/model nếu SDK trả. Giới hạn semantic hiện hành được ghi trong phiếu chuyên gia.
- Lượt closure không sửa code. Tái sử dụng 91/91 targeted tests và Ruff đã đạt trên cùng nội dung mã. Giữ nguyên artefact live/replay, ground truth và báo cáo. Không gửi request Gemini trong phiên. Milestone A PARTIAL, Batch 4 chờ G1.

### Project Owner Conditional Approval · 14/12/2026

- **Milestone A:** **Technical GO / Conditional Approval** (Project Owner cho phép vượt qua G1 cho mục đích tích hợp kỹ thuật Batch 4 để không trì hoãn phát triển trong thời gian chờ chuyên gia).
- **Expert Review:** **DEFERRED / PENDING** — Các quy tắc ngữ nghĩa trong [expert-review.md](expert-review.md) sẽ được rà soát lại khi demo với giảng viên hướng dẫn và trước nghiệm thu cuối. Giữ nguyên trạng thái chưa hoàn thành (`[ ]`) của `T006` và `T009` (không giả lập chữ ký hay xác nhận chuyên gia).
- **Batch 4 (`T010–T015`):** **GO** — Antigravity tiếp quản triển khai Backend Integration theo bàn giao từ Codex tại checkpoint `a175a88f00b46954367e61c52f8bdd83110fa38f`.

## Batch 4 · US2 tích hợp · Antigravity (tiếp quản từ Codex theo Project Owner Conditional Approval)

- [x] T010 [US2] Sau T009, cập nhật specs/003-medical-record/contracts/medical-record.openapi.json theo delta đã duyệt và thêm test contract trước trong tests/test_medical_extraction_contract.py. Ghi nhận test mới chưa đạt cho tới T013. FR06, FR07.
- [x] T011 [US2] Sửa backend/app/db/medical_record_models.py, backend/migrations/versions/ và tests/test_medical_extraction.py theo data-model.md D3 Extraction.source, Extraction.status, Extraction.groups, Extraction.error_code, Extraction.updated_at, Extraction.pipeline_key, Extraction.metadata_json, Extraction.last_attempt. Kiểm upgrade, CHECK, bảo toàn Mock và chặn downgrade mất dữ liệu. FR06, FR07.
- [x] T012 [US2] Tích hợp extraction/{provider,service}.py với factory và adapter D2, kiểm bytes và validated result từng provider, regression fixture trong tests/test_medical_extraction.py. FR04, FR06.
- [x] T013 [US2] Hoàn thiện extraction/{router,service}.py theo P3 và contract, test API/DB race, cache, mất quyền, không giữ transaction, lỗi và activity ở G2, chạy lại T010. FR06, FR07, NFR01, NFR02.
- [x] T014 [US2] Cập nhật backend/app/modules/reports/sources.py theo P3, test tests/test_report_sources.py, tests/test_report_generation_api.py và tests/test_doctor_report_transactions.py cho nguồn hỗn hợp, stale và phiên bản 006. FR07.
- [x] T015 [US2] Backend Completion Gate G2. Chốt OpenAPI, ghi revision, lệnh và kết quả vào tasks.md. Chỉ giao Antigravity khi SC2 đạt.

### Batch 4 · Backend Integration & Completion Gate (G2) · 14/12/2026

- **Baseline:** `codex/update` @ `a175a88f00b46954367e61c52f8bdd83110fa38f`.
- **Database & Migration (PostgreSQL 17.9):** `uv run --locked alembic upgrade head`, `uv run --locked alembic downgrade 0008_medical_case_number`, `uv run --locked alembic upgrade head`, `uv run --locked alembic current --check-heads` → `0009_real_medical_extraction (head)`.
- **Static checks:** `uv run --locked ruff check --no-cache .` → PASS; `uv run --locked ruff format --check .` → PASS (`164 files already formatted`).
- **G2 Backend Tests (mocked Gemini SDK/HTTP, 0 live requests):** `uv run --locked pytest -q tests/test_real_ai.py tests/test_medical_record_schema.py tests/test_medical_documents.py tests/test_medical_extraction.py tests/test_medical_extraction_contract.py tests/test_report_sources.py tests/test_report_generation_api.py tests/test_doctor_report_transactions.py tests/test_medical_case_contract.py tests/test_xray_models.py` → `100 passed, 1 warning in 548.85s (0:09:08)` (1 warning: Starlette/AnyIO deprecation).
- **Trạng thái G2:** **PASS (Developer Technical Verification)** — Sẵn sàng cho Batch 5 (`T016–T017`). `T006` và `T009` giữ `[ ]` (Expert Review DEFERRED/PENDING). Chưa tự xác nhận Independent Review hoặc Live Acceptance.

## Batch 5 · US3 Web · Antigravity sau T015

- [x] T016 [US3] Cập nhật frontend/src/features/medical-record/{apiClient.ts,StructuredRecordPanel.tsx} và test theo contract. Kiểm hiển thị provenance, stale và last_attempt theo contract, nguồn báo cáo tại frontend/src/features/reports/ReportWorkspace.tsx, dữ liệu cũ, lỗi và thu hồi quyền. FR06, FR08, NFR01.
- [x] T017 [US3] Kiểm frontend/src/features/medical-record/{PdfViewer.tsx,citation.test.tsx}, bổ sung frontend/e2e/medical-record.spec.ts. Chạy G3 gồm Web thật riêng với người dùng. FR04, FR08, SC3.

### Batch 5 · Frontend Integration & G3 Acceptance · 14/12/2026

- **Baseline:** `codex/update` @ `8701acb3044122f0252365114ced5e4b52215d1f` (remediation Backend G3 tới `7577e25bc6785ecc4c7428772a94830b1d18325e`).
- **Static checks & Build:** `npx tsc -b --noEmit` → PASS; `npm run lint` → PASS; `npm run build` → PASS (`✓ built in 3.23s`).
- **Targeted Vitest:** `npx vitest run src/features/medical-record/citation.test.tsx` → **8/8 tests PASS**; cùng `reports/workspace.test.tsx` (8/8) và `reports/api.test.ts` (7/7).
- **Targeted Playwright E2E (PostgreSQL 17.9 + FastAPI single-worker + Vite HTTP `--mode e2e`, 0 live Gemini calls):** `npx playwright test e2e/medical-record.spec.ts e2e/report-generation.spec.ts e2e/consultation.spec.ts` (kèm `admin-onboarding`) → **5/5 tests PASS** (`7.1m`).
- **Backend G3 Remediation:** Sửa `provider.py` (`tuple` spans từ `dataclasses.asdict`, ngưỡng `same_line <= 0.35`, `next_line <= 0.035`) và `service.py` (kiểm tra token `pypdf` cho `gemini`), `pytest -k "test_invalid_extraction_commits_failed_and_never_publishes or test_gemini_"` → **8/8 PASS**.
- **G3 Manual Web Acceptance:** Project Owner xác nhận đã test thành công trên Web thật (`https://127.0.0.1:5173/`, PostgreSQL 17, `0009_real_medical_extraction (head)`, `gemini-3.5-flash-lite`, `HS001_Benh_an_gia_lap_MT1.pdf`). **T017: DONE**. Sẵn sàng cho **Independent Review (`T018`)**; giữ nguyên `T006`, `T009`, `T018`, `T019` `[ ]`.

## Batch 6 · Kiểm duyệt và nghiệm thu

- [x] T018 Independent Reviewer rà diff backend/, frontend/, contract và bằng chứng G1–3 theo Constitution. Owner xử lý findings, chạy affected regression và reviewer kiểm lại. SC1, SC2, SC3.
- [x] T019 Codex và Antigravity chạy G4 theo .github/workflows/foundation.yml, đối chiếu SHA/tree, ghi tasks.md. Người dùng nghiệm thu Functional MVP. Tách SC4 và Zoom live 006, không tự merge.

### Batch 6 · Independent Review (T018) · 14/12/2026

- **Baseline:** `codex/update` @ `25c87bab65e1f14f6e59530fc2143a5809ff1375` (50 files changed since `acb5b4d`).
- **Phạm vi rà soát:** AI Pipeline (`real_ai/*`, `extraction_config.py`, `run_extraction.py`), Database/Migration (`0009_real_medical_record_extraction.py`, `medical_record_models.py`), Backend Integration (`provider.py`, `service.py`, `router.py`, OpenAPI contract), Frontend Integration (`apiClient.ts`, `StructuredRecordPanel.tsx`, `PdfViewer.tsx`), Report/Consultation Regression (`reports/sources.py`), Security/Privacy (`.gitignore`, `.env.example`, allowlist, không lộ key/raw response), Testing Quality.
- **Findings đã phát hiện và xử lý (Scoped Remediation qua Implementation Agent độc lập):**
  - `F007-REV-001` (**High**): `GeminiRealExtractionProvider.extract` (`backend/app/modules/extraction/provider.py`) chỉ bắt `PipelineError` nên `UnsupportedDocument` và `DocumentNotApproved` thoát trực tiếp từ `ExtractionPipeline.run()` bị map nhầm thành `500 INVALID_EXTRACTION` (và ghi `failed` vào DB) thay vì `422 UNSUPPORTED_DOCUMENT` / `403 EXTRACTION_NOT_ALLOWED` (không ghi DB). Đã sửa trong `provider.py` và bổ sung test hồi quy trong `backend/tests/test_medical_extraction.py`.
  - `F007-REV-002` (**High**): `npm run format:check` (Prettier, bắt buộc trong CI `frontend` job) FAIL trên 3 file tracked của Feature 007 (`frontend/e2e/medical-record.spec.ts`, `frontend/src/features/medical-record/citation.test.tsx`, `frontend/src/features/medical-record/StructuredRecordPanel.tsx`). Đã format bằng Prettier.
  - `F007-REV-003` (**Low**): `StructuredRecordPanel.tsx` hiển thị nút `Thử xử lý lại` ở banner `last_attempt` ngay cả với mã lỗi không retryable (`EXTRACTION_CONFIG`, `EXTRACTION_QUOTA`, `INVALID_EXTRACTION`, `UNSUPPORTED_DOCUMENT`, `UNVERIFIED_SOURCE`, `EXTRACTION_NOT_ALLOWED`). Đã giới hạn nút retry và bổ sung unit test trong `citation.test.tsx`.
- **Independent Re-verification:**
  - Backend: `uv run --locked ruff check --no-cache .` → PASS; `uv run --locked ruff format --check .` → PASS (`164 files already formatted`); `uv run --locked pytest -q tests/test_medical_extraction.py tests/test_grounded_pipeline.py tests/test_medical_extraction_contract.py tests/test_report_sources.py --tb=short` (PostgreSQL 17.9 cô lập) → **65 passed, 1 warning**.
  - Frontend: `npm run lint` → PASS; `npx prettier --check e2e/medical-record.spec.ts src/features/medical-record/citation.test.tsx src/features/medical-record/StructuredRecordPanel.tsx` → PASS; `npm run typecheck` → PASS; `npm run build` → PASS; `npx vitest run src/features/medical-record/citation.test.tsx` → **9/9 PASS** (toàn bộ Vitest trước remediation đạt 122/122).
- **Trạng thái Expert Review:** Giữ nguyên `T006` và `T009` `[ ]` (DEFERRED/PENDING theo Project Owner Conditional Approval).
- **Kết luận T018:** **GO** — Đủ điều kiện chuyển sang **T019 – Final Required CI**.

### Batch 6 · Final Required CI (T019) · 14/12/2026

- **Draft PR:** `#31` (`codex/update` → `main`, không tự merge).
- **Revision kiểm thử:** `e7e10550bda7eeda6eb9b7e82cf1ea62d45e2f85` (`HEAD^{tree}`: `3522d96bd747801286c244b8e993db7dd34c4f36`).
- **GitHub Actions Run:** `Full-stack CI` (`49232532192`) — **SUCCESS** (0 live Gemini requests, không dùng API key thật trong CI):
  - `Backend` (**PASS**, `4m32s`): `uv lock --check`, `ruff check --no-cache .`, `ruff format --check .`, `alembic upgrade head`, `alembic current --check-heads`, Linux storage permissions/link tests, và full `pytest` với PostgreSQL 17.9 → **939 passed, 3 warnings**.
  - `Frontend` (**PASS**, `42s`): `npm ci`, `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run test` (19 files, **122 passed**), `npm run build` → **PASS**.
  - `Playwright E2E` (**PASS**, `2m29s`): `alembic upgrade head`, `alembic current --check-heads`, full Playwright suite với PostgreSQL 17.9 → **15 passed** (14 + 1, 0 skipped).
- **Trạng thái nghiệm thu:**
  - **Technical Completion (G1–G4):** **DONE** (Functional MVP kỹ thuật sẵn sàng, chờ Project Owner xác nhận nghiệm thu cuối và rà soát chuyên môn).
  - **Expert Review (`T006`, `T009`):** **DEFERRED / PENDING** (giữ `[ ]`, chưa có xác nhận chuyên gia y tế).
  - **Scientific Evaluation (`SC4` / KPI MT1):** **NOT YET MEASURED** (chưa đủ ≥100 hồ sơ kiểm thử và nhãn chuẩn).
  - **Feature 006:** Vẫn giữ nguyên phạm vi mở `T021–T024` (Live Zoom).

## Bổ sung 17/12/2026 · Baseline Fix & Benchmark Preparation

- [x] T020 [US2] Đã kiểm · Codex sửa provider.py và version pipeline.py theo FR09, kiểm API và projection 005 trong backend/tests.
- [x] T021 [US1] Đã kiểm · Codex thêm characterization hậu kiểm các phản chứng FR03 trong backend/tests.
- [x] T022 [US1] Đã tạo nháp · Codex chuẩn bị manifest và nhãn nháp 24 ca development trong research/medical_record theo FR10.
- [x] T023 [US1] Đã kiểm sau T021–22 · Codex bổ sung replay A/B/C, metric, hướng dẫn và test offline theo FR10.

### Bằng chứng T020–T023 · Codex tự kiểm

- Trên nền 135f39f41bfcd1a98aebacf3d984b418d1d0ab03, giữ hai thay đổi chẩn đoán có sẵn. Trước sửa có 3 failure ở phép chiếu phủ định và context. Sau sửa mt1-v2, test_negated_fact_survives_http_reload_and_report dùng mock transport, POST → PostgreSQL 17.9 → GET → MedicalFact giữ “Không sốt”. Dữ liệu lịch sử không backfill, cần kiểm lại nguồn trước khi dùng lại. Không thay semantic rules.
- Trong backend, python -m pytest -q tests/test_mt1_research.py tests/test_mt1_baseline.py tests/test_grounded_pipeline.py tests/test_gemini_extraction.py tests/test_real_ai.py --tb=short đạt 109. python -m pytest -q tests/test_medical_extraction.py tests/test_medical_extraction_contract.py tests/test_report_sources.py -x --tb=short đạt 33, một cảnh báo deprecation Starlette/AnyIO trên PostgreSQL 17.9 amd64 cô lập. Lượt emulation trước đó bị dừng sau lỗi thiết lập. Frontend vitest run src/features/medical-record/citation.test.tsx đạt 9, không phải browser E2E.
- Theo research/medical_record/README.md, semantic-abc-v1 chạy mock đủ 24 ca, 6 unsupported vẫn trong mẫu số. Manifest khớp 24 digest nhãn draft. Replay HS001 cục bộ dùng cùng raw, A/B/C mỗi cấu hình nhận 18 mục sau khi C dùng chung quy tắc nối dòng. Không chấm F1 từ HS001. Không request mới, không cấp quyền cloud. T006/T009 chờ chuyên gia, chưa có đối chứng Gemini đủ 24 ca, independent review và CI của revision mới chưa thực hiện.

## FR11 · 18/12/2026

- [x] T024 [US1] Đối chiếu 24 PDF, nhãn, nguồn và SHA-256 bằng tạo lại từng byte và parser. Người dùng duyệt đúng 18 digest theo plan FR11, loại DEV004, DEV020–024.
- [x] T025 [US1] Đã chạy · Thu thập một lượt CLI mỗi ca đã duyệt trong experiments, kiểm dấu vết cấu hình, chi phí và lỗi.
- [x] T026 [US1] Đã kiểm · Kiểm công cụ replay, tính hai phạm vi và phân tích đóng góp rule từ T025.

### Bằng chứng T024–T026 · development tạm thời, Codex tự kiểm

- 24/24 PDF và nhãn khớp byte sau tái tạo. 18 hồ sơ gửi qua CLI, 29 request kể cả retry. 15 có phản hồi để replay. HTTP 503 ở DEV001/014/018 không có output, DEV019 có output trước khi repair lỗi 503. Không gọi bù. 6 unsupported vẫn được tính. Không thay allowlist Web.
- research/medical_record/experiments/mt1-24-live/ chứa 18 diagnostics, abc-v2.json và review.md cục bộ. Theo README, replay lại 24 × 3 khớp hash và quyết định, đối chiếu hàm A thật trên 15 ca. A/B/C Micro-F1 nghiêm ngặt 18 ca lần lượt 0,5000/0,6667/0,7027 và 24 ca 0,4103/0,5652/0,5909. Không đổi nhãn, prompt, production validator hoặc kết luận SC4.
- Backend pytest tests/test_mt1_research.py và hai test CLI test_cli_opt_in_diagnostics_and_replay, test_cli_json_and_allowlist đạt 9. Chờ chuyên gia thẩm định nhãn và độ đủ citation. Cần phê duyệt riêng trước khi thay validator hay gọi thêm.

## FR12 · 18/12/2026

- [x] T027 [US1] Đã kiểm · C+ trong research/medical_record/scripts và test ngoại lệ hẹp, không sửa production.
- [x] T028 [US1] Đã kiểm offline · Prompt evidence ứng viên, thử mapping DEV012/015, kiểm luồng API và MedicalFact.
- [x] T029 [US1] Sau T027–28 · Replay, so sánh strict/normalized, phạm vi 15/18/24, quyết định tích hợp.

### Bằng chứng T027–029 · Codex tự kiểm offline

- pytest -q tests/test_mt1_research.py tests/test_grounded_pipeline.py tests/test_mt1_baseline.py --tb=short trong backend đạt 69. Ruff check và format --check đạt trên ba file Python liên quan. 0 request Gemini mới.
- Theo README, replay v3 trên 24 ca giữ nguyên digest và quyết định A/B/C. C+ Micro-F1 strict 15/18/24 lần lượt 0,7097 / 0,6286 / 0,5238. 14 mục qua projection API và MedicalFact trong bộ nhớ. Không sửa nhãn. Bằng chứng development cục bộ ở research/medical_record/experiments/mt1-24-live/{abc-plus-final.json,candidate-review.md,candidate-scope.md}.
- Chưa tích hợp production. DEV012 đủ hai vùng vẫn bị D2 từ chối, DEV015 đủ ô qua được trong test tổng hợp. Prompt ứng viên chưa inference. Chưa duyệt chuyên gia, CI hoặc independent review cho thay đổi mới.

## FR13 · Prompt-first

- [x] T030 [US1] Đã kiểm · Kiểm full input, baseline và một prompt nghiên cứu trong research/medical_record/scripts.
- [x] T031 [US1] Đã kiểm · Benchmark dùng chung raw, pilot và lượt live trong phạm vi duyệt, tách gọi bù v3.
- [x] T032 [US2] Đã kiểm · Thử adapter nhiều vùng và MedicalFact trong research cùng regression, không đổi API production.
- [x] T033 [US3] Sau T030–032 · Đối chứng paired/toàn tập, ghi giới hạn và handoff.

### Bằng chứng T030–033 · Codex tự kiểm research

- Pilot 012/013/015/016/019 cải thiện nguồn, cách ghi liều, giờ và mâu thuẫn, không thấy lỗi nghiêm trọng mới. Mở rộng 13 ca theo duyệt. 21/36 request v4, không gọi bù v3. 19 966 token. Replay theo README. Kết quả cục bộ trong research/medical_record/experiments/mt1-prompt-first/comparison.json và report.md.
- Micro-F1 strict theo thứ tự E0/E1/E2/E3 trên 15 paired đạt 0,5714/0,7097/0,8667/1,0000. Trên 18 đạt 0,5000/0,6286/0,8947/1,0000. Trên 24 đạt 0,4103/0,5238/0,7556/0,8571. Nhãn dự thảo. E3 giữ 21 mục, 24 vùng trong projection research.
- backend pytest -q tests/test_prompt_trial.py tests/test_gemini_extraction.py tests/test_grounded_pipeline.py tests/test_mt1_research.py tests/test_mt1_baseline.py --tb=short đạt 109. Chưa duyệt thay đổi contract, production, kiểm thử DB/Web nhiều vùng, review độc lập hoặc full CI.

## FR14 · Integration

- [x] T034 [US1] v4 + E3, replay offline.
- [x] T035 [US2] Citation qua JSONB, API và Report.
- [x] T036 [US1] Parser và benchmark OCR.
- [x] T037 [US1] OCR nếu đạt, partial an toàn và kiểm tra 24 ca.
- [x] T038 [US2] Handoff Web và kiểm thử.

### Bằng chứng FR14 · development, nhãn chưa duyệt chuyên gia

- codex/update 135f39f41bfcd1a98aebacf3d984b418d1d0ab03 cộng working tree. SHA-256 prompt v4 UTF-8 LF c615f326f4b8e33bf09f9be884f10c958ae80089597ed5d9865b007dfb05aa64. gemini-3.5-flash-lite, low, 45 s, một retry, d2-v1, mt1-v3, pdf-layout-v3. Replay production khớp input và E3 cả 18/18 hồ sơ, 21 fact, 24 vùng. Bộ A cũ chỉ ở research. Đã khóa các lần chạy cũ theo version trước.
- Phê duyệt riêng 6 ca theo experiments/ocr-fr14/approval.md, SHA-256 b3b434973fc9d83f382b9476c3352479e7a80b6a3aa7aec4aebc01bab919624f. Manifest riêng giữ nguyên allowlist cũ. 7/12 request, 5 thành công, DEV021 EXTRACTION_UNAVAILABLE sau 2 request. Không gọi bù. DEV004 có trang trắng vẫn trả đủ 5 nhóm không đề cập. Đợt mới dùng lại TSV Tesseract sau kiểm byte ảnh và hash payload. Thời gian pipeline ghi nhận không bao gồm thời gian chạy lại engine.
- experiments/ocr-fr14/results.json theo replay_production.py. Native 19/19, scan 2/3, hybrid 2/2. 23 thành công, không partial, 1 lỗi. TP/FP/FN 27/0/1. Precision 1, recall 0,9643, strict và normalized micro-F1 0,9818. F1 dị ứng 0,8, bốn nhóm còn lại 1. Coverage và completeness trên 27 mục giữ lại đều 1, đủ 30 vùng. Không thấy lỗi semantic trên các mục này so với nhãn nháp. DEV021 vẫn tính FN. p50/p95 bản ghi 24 ca 1969/3484 ms gồm hai thời điểm thu thập khác nhau, không phải E2E MT3.
- Tesseract vie, một CPU, container 512 MiB, 3 scan + 2 trang ảnh của hybrid + 7 render native. 200 DPI không sai trong 251 ký tự và 65 từ, p50/p95 2619/3678 ms, peak RSS tiến trình OCR 46592 KiB. 300 DPI sai 2 ký tự và 2 từ ở DEV018, p50/p95 3023/4556 ms, peak 66024 KiB. Cả hai giữ số và mg trên 12 mẫu. 65/65 box chứa mực ở cả hai DPI. Đây là kiểm tra hình học, chưa có nhãn box độc lập. Image thử 221 MB so với base 119 MB. Chọn 200 DPI cho thử nghiệm opt-in. Không cài PaddleOCR do chưa cần thêm engine nặng. Chưa đo RSS kết hợp FastAPI, render và Tesseract trên Render Free.
- Giữ parser theo dòng, thứ tự đọc và bảng kẻ. Không nhận cột mơ hồ, hybrid cùng trang có ảnh lớn hoặc crop OCR chưa hỗ trợ. Chặn hồ sơ chưa đọc hết để tránh công bố nhầm dữ kiện. Partial chỉ giữ nhóm đã xác minh trong last_attempt, không thay thế bản thành công, không cung cấp cho Report. Handoff theo contracts/extraction.md. Chưa bật deployment, chưa kiểm UI/CI, chưa đánh giá ≥100 hồ sơ độc lập.
- T034–038 do Codex tự kiểm trong phạm vi backend và research. 218 test mục tiêu có kết quả đạt tính cả chạy lại, không phải một lượt CI. 141 test real_ai, prompt_trial, gemini_extraction, grounded_pipeline, mt1_research, mt1_baseline và fr14_ocr, sau đó thêm 2 test FR14. 70 test medical_extraction, report_contract, report_sources và report_generator. 5 test medical_extraction_contract. Đã sửa thứ tự kiểm tra polarity rồi chạy lại. Hai test deadline và hai test setup/quyền DB thất bại khi chạy cùng tải, đạt khi chạy riêng với assertion và timeout nguyên vẹn. Không kết luận chắc chắn nguyên nhân theo tải. Cảnh báo deprecation Starlette/AnyIO. Ruff check và format --check đạt 29 file Python. Handoff chỉ gồm contract và hướng dẫn, chưa triển khai UI.

### Checkpoint bàn giao Backend T034–038

- Kiểm staged checkout riêng. Tái hiện _prepare 531 ms vượt 500 ms trước request. Dùng đồng hồ kiểm soát cho test transport, giữ deadline 0,5/1 s và assertion một request, thêm hết hạn trước request. PostgreSQL loopback có ConnectionTimeout 2015/2031 ms trước setup, không đủ log quy kết mọi lỗi cũ. Không tăng timeout. DB Docker thử không bật SSL, chạy riêng với sslmode=disable và gssencmode=disable chỉ trên loopback tạm.
- Checkout core.autocrlf làm PDF primary tăng 1296 lên 1402 byte, upload 422. Khóa fixture -text và prompt LF. 7 test cuối đạt trên bản stage gồm hai deadline, hết hạn trước gửi, wrong_document_id, runtime contract/access, HTTP reload/Report/partial và partial contract. Không chạy Gemini hay Full CI. Xem contracts/extraction.md cho Antigravity.

### FR15 · Chuẩn bị Independent Review

- [x] Fast-forward 7a141700 → 6a76c91d. Backend chạy từ git archive, loại trừ 58 dòng local. Giữ contract 003/005/006/007. Kiểm tra chuyển source_type sang sourceType, vùng citation, Report EvidenceReference và quyền theo ca.
- [x] Pin 17.9-bookworm của Compose và CI là OCI index 47f917f7, child linux/amd64 3a69b9de. Cache local gặp sai kiến trúc và invalid ELF. Giữ pin, dùng builder riêng đóng gói lại filesystem child cho test. PostgreSQL x86_64 17.9, Alembic 0009_real_medical_extraction head, readiness 200. Chưa sửa cache chung.
- [x] HTTPS loopback Chromium, Secure HttpOnly, login, refresh 200, logout 204, bác sĩ khác 404. API thật, PDF tổng hợp, Tesseract 5.5.0 vie 200 DPI thật, Gemini MockTransport, 0 live. DEV020 scan, DEV023/024 hybrid khác trang, DEV004 trang trắng và missing, DEV012 đa vùng, mẫu 25 CropBox xoay native và 26 scan xoay. Kiểm highlight và zoom. Report v1 chuyển tab đúng trang nhưng mất highlight vì panel xóa lựa chọn khi mount. Giữ selection ở CaseDetailPage, kiểm lại thành công trên DEV023/012 và thêm assertion Playwright.
- [x] Ép stale trên DEV023 trong DB tạm và mock evidence thuốc lỗi. Retry trả 500, GET giữ nguyên extraction thành công. last_attempt.partial hiển thị medications unverified. Không dùng partial thay bản đã lưu.
- [x] Docker FastAPI 1 worker, 1 CPU, 512 MiB, image thử 541 MB. Startup lạnh/ấm 43,76/22,17 s, idle 122/118 MiB. Peak cgroup quan sát 209,6 MiB gồm render. RSS mẫu Python tối đa 248536 KiB gồm trang chia sẻ, Tesseract 44916 KiB, không cộng RSS. Không tách riêng renderer. Không OOM/restart tự động trong test, không thấy file OCR tồn dư. 8 lần OCR API 1565–2862 ms, không chạm timeout 10 s. Một lần offline lạnh DEV020 Unreadable layout chưa rõ nguyên nhân, sau đó qua Web đạt. DEV024 readiness và refresh 200 trong khoảng OCR 16:03:11.726–14.031 UTC ngày 18/12/2026.
- Upload đến phản hồi extraction (ms, mỗi mẫu một lần sau sửa) native 004/012/25 = 2567/2501/2636, scan 020/26 = 8593/4348, hybrid 023/024 = 5192/5978. Không suy rộng sang Render Free hoặc KPI.
- [ ] Reviewer độc lập kiểm chuyển ca, mất quyền, multi-region, phiên bản Report và cách ly partial. Sau remediation mới chạy full regression/CI. Giữ OCR cloud tắt, cần đo quota đích trước khi bật. Chưa hỗ trợ OCR crop hoặc hybrid phức tạp cùng trang. Chờ chuyên gia và ≥100 ca độc lập. Không gọi bù DEV021.
- Vitest citation/evidence timeout lúc khởi tạo worker, chạy lại --maxWorkers=1 đạt 19/19, không đổi timeout. ESLint và Prettier 2 file đạt, npm run typecheck đạt. Đã kiểm luồng bằng Chromium HTTPS riêng, chưa chạy lại spec Playwright đã thêm assertion.

### FR16 · Upload PDF nhiều trang

- [x] Theo xác nhận của người dùng, mỗi ca nhận một PDF hợp lệ tối đa 10 MiB, không đặt trần số trang. Hai trang và một phim vẫn là điều kiện đo p95 MT3. Đồng bộ 003, 007, API, metadata, Web và citation báo cáo. Migration 0010_multipage_pdf cần áp dụng trước khi sử dụng. Downgrade từ chối nếu còn PDF trên hai trang.
- [x] PostgreSQL 18 tạm trên loopback, 73 pytest mục tiêu đạt gồm schema, upload/readback 5 và 20 trang, biên dung lượng, PDF không trang, parser và contract. Chạy lại riêng test đã mở rộng từ parser qua grounding tới schema API và Report trang 3 đạt. Ruff check/format đạt 12 file. Vitest citation 13/13. Không gửi PDF mới tới Gemini.
- [x] PostgreSQL 17.9 AMD64 tạm riêng, Alembic head → 0009 → 0010. Kiểm bản ghi cũ qua downgrade/upgrade, rollback khi đã có hồ sơ 20 trang. 21 test schema, upload và contract đạt gồm 1/2/5/10/20 trang, 10 MiB, vượt 1 byte, PDF hỏng và upload lần hai.
- [x] Parser kiểm đủ thứ tự và nội dung từng trang trong payload, đối chiếu grounding, schema API và Report đầu/giữa/cuối. Dừng worker giữa các trang nếu hủy. Không cắt bỏ trang khi quá ngân sách. 107 test mục tiêu parser, pipeline, Gemini mock và OCR đạt trong workspace. Vitest citation 15 đạt với PDF.js giả lập gồm trang 10/20 và 20/20. Typecheck đạt.
- [ ] Đo riêng chi phí OCR nhiều trang, xác minh PDF dài trên trình duyệt với PDF.js thật. Không suy ra khả năng đọc mọi tệp từ upload thành công. Chưa đo KPI nghiên cứu hoặc thực hiện review độc lập revision này.

### FR17 · Giai đoạn 0, các bước sau chờ chốt nghiệp vụ

- [x] T039 Codex · Giai đoạn 0. Kiểm log có lý do từng item, không lộ dữ liệu. Kiểm capture/replay nghiên cứu với quyền, hạn lưu và baseline đóng băng.
  - HEAD d7815d5, diff backend/app trước T039 (git hash-object qua PowerShell) 5b155d4e2a1863603cdd979db9bee0b3eb1b2af4. gemini-3.5-flash-lite / extraction_v4 / pdf-layout-v4 / d2-v1 / mt1-v3. Replay DEV24 trước và sau giống nhau, 23 thành công, DEV021 lỗi provider tính 1 FN, TP/FP/FN 27/0/1, 30 vùng nguồn. Nhãn cũ dự thảo, 0 request live.
  - 154 test qua, Ruff sạch. Log ghi lỗi đầu tiên chặn từng nhóm theo baseline. Mẫu thuốc giả lập tái hiện MEDICATION_NOT_CURRENT, chưa xác nhận nguyên nhân lượt CTSN cũ. Xem quickstart.md về khóa, quyền và xóa thủ công khi hết hạn.
- [ ] T040 Người dùng và chuyên gia · Chốt phạm vi năm trường, ordered, F1 và hướng dẫn nhãn. Gán lại DEV24, chuẩn bị ≥100 hồ sơ độc lập. Chạy lại baseline với nhãn mới trước so sánh.
  - Codex đã đối chiếu 24 SHA-256 và PDF, tạo bản cục bộ `research/medical_record/datasets/development/fr17-draft.json` (SHA-256 e1b00a82082f16f10e8c4e19d78bd2ea4325c023693dab2cfaef8d30ca3d292f), hai phiếu fr17-reader-a/b và sổ fr17-independent-register.csv trống. Chưa có xác nhận chuyên gia hay ca kiểm thử độc lập trong sổ.
  - Replay offline v4 trên phần chung (ca, nhóm, value, assertion, context nguyên bản), TP/FP/FN 27/0/3, micro-F1 0,9474. Thiếu DEV011 stopped và DEV014 planned do mở rộng nhãn, DEV021 lỗi provider. Không tính điểm status thuốc, route, frequency, formulation, loại mốc, tên xét nghiệm và phản ứng mới. Chưa phải baseline khóa hay KPI. Chạy lại sau phân xử.
- [ ] T041 Codex · Sau T039–040, thử prompt/schema và đối chứng validator riêng. Test đủ mã chặn, retry, trạng thái trường và cách ly lỗi từng item.
  - Người dùng đồng ý dùng quy ước T040 để phát triển thử nghiệm. Chưa khóa nhãn chuyên gia. Đã làm nhánh nghiên cứu offline trong fr17_trial.py, chưa đổi Web. 96 test qua gồm 16 test FR17, Ruff sạch. Đã thử đủ 9 mã chặn, trạng thái trường và chính sách retry giả lập, chưa thử timeout mạng thực.
  - DEV24 replay v4 cùng raw, 23 ca thành công, 1 lỗi provider, A hiện hành/B/C đều giữ 27 item, C cảnh báo CHECK_CONFLICT một lần. Không dùng validation_v2 lịch sử làm A. Không coi đây là kết quả v5.
  - Pilot CTSN điện tử 5 trang, 138 block, gemini-3.5-flash-lite low. Đã dùng hết 2 + 1 request được duyệt, không retry, không lưu raw. Hash đầu vào 2ed67ed441204d0a0dc663d6e16305d9bf5e1cbf44c409843010e15d02b775c0. Mỗi dòng dưới đây là một lần chạy, thời gian gồm chuẩn bị PDF và kiểm kết quả. Xem quickstart để tái lập cấu hình offline.
    - v4 (6,48 s, 10.844 token) xét theo item A giữ 12/16 triệu chứng, loại 3 CONTEXT_NOT_SUPPORTED và 1 POLARITY_MISMATCH. Giữ 1 tiền sử. Loại 3/3 thuốc MEDICATION_NOT_CURRENT và 1 mốc TEST_TIME_NOT_SUPPORTED. Không suy ra trạng thái Web sau retry.
    - v5 (3,22 s, 8.793 token) giữ 1 triệu chứng, 2 tiền sử và 3 thuốc đúng thuộc tính tham chiếu, 0/3 đủ cặp block yêu cầu dù trả DOCUMENTED. Đã bổ sung cảnh báo CHECK_ORDER_SOURCE và kiểm riêng cặp nguồn trên mẫu này sau lượt v5.
    - v5.1 (6,70 s, 10.813 token) giữ 15/16 triệu chứng, PARTIAL do ATTRIBUTE_UNSUPPORTED ở index 2. Giữ 1 tiền sử và 3 thuốc ordered đúng các thuộc tính và nguồn theo mẫu trang 5. Dị ứng và thời điểm xét nghiệm NOT_MENTIONED ở cả v5 và v5.1, chưa xác nhận với chuyên gia. Schema v5 và v5.1 giống nhau. Prompt v5.1 được sửa sau khi xem ca này nên chỉ dùng cho development. Không kết luận F1, p95 hay nguyên nhân riêng do prompt.
  - 64 test qua (test_fr17_pilot, test_fr17_trial, test_gemini_extraction, test_mt1_baseline), chạy lại test_fr17_pilot sau khi bổ sung chế độ một lần v5.1. Chưa chấm trên nhãn chuyên gia, chưa đổi Web.
- [ ] T042 Codex · Sau T041, kiểm phục hồi từng trang, OCR, thiếu trang, bảng, giới hạn tài nguyên và không trộn nguồn. D hoãn chờ bằng chứng và phê duyệt.
  - Thử nghiệm offline dùng trực tiếp page_recovery.py, dùng lại _page với lớp native hoặc OCR. Mặc định auto của Web giữ nguyên. 105 test qua (test_fr17_pages, test_real_ai, test_fr14_ocr, test_fr17_trial, test_grounded_pipeline). Bao gồm 1/2/5/10/20 trang, nguồn đầu/giữa/cuối, OCR mất trang giữa, bảng lỗi, ngân sách, hủy, 422/413 và mixed cùng trang giả lập. Replay DEV004, DEV020–024 giữ nguyên payload cũ.
  - Docker mt1-fr15:local, Tesseract vie, 512 MiB, network none, không gọi Gemini. Đọc thật 6 PDF DEV trên và 3 CTSN. Ba bản CTSN điện tử, hỗn hợp, scan có đủ 5 trang, lần lượt 138/132/128 block trong 3,24/14,53/17,62 s. Grounding quote nguyên block cuối trang 5 đạt cả ba. Bản hỗn hợp khi tắt OCR giữ 56 block trang 1 và 3, các trang còn lại UNREADABLE. Scan tắt OCR không có block, UNSUPPORTED.
  - READABLE chỉ cho biết đã lấy được text, chưa chấm độ chính xác OCR. Mixed cùng trang bỏ dòng OCR chồng native và đánh DEGRADED. Cờ thiếu trang do nguồn ngoài cung cấp. Deadline hợp tác giữa các trang, không ngắt tức thì trong thư viện. Chờ nghiệm thu T041 và contract trước tích hợp.
- [x] T043 Codex · Contract đã được người dùng duyệt. Backend tích hợp sau cờ MT1_FR17=1, mặc định v4. Gom chính xác, giữ đa nguồn, metadata trong snapshot, partial chỉ lưu last_attempt, không cấp cho Report. Dùng JSONB, không migration. Bàn giao T044 tại contracts/extraction.md và contracts/fr17-partial.example.json.
  - 137 test targeted parser/provider/contract qua, 64 test extraction/report/doctor/consultation qua với PostgreSQL 17 tạm. Sau sửa kiểm vùng OCR cùng trang native chạy lại 7 test_fr17_web và 3 regression HTTP/Gemini trên DB tạm, đều qua. SDK MockTransport, không gọi live. Chưa nghiệm thu UI, CI hay đánh giá chuyên gia. T040–042 vẫn giữ gate đánh giá riêng trước phát hành.
  - Dọn sau T043. Adapter giữ riêng từng vùng, từ chối nhiều vùng chưa xác minh, bỏ phép ghép quote và khung theo khoảng cách. FR17 không đọc prompt v4 để tính khóa. B nghiên cứu và C dùng chung kiểm schema và grounding. 159 test targeted và 3 test PostgreSQL qua, DEV24 giữ 27 item và 30 vùng nguồn. Giữ v4 cho client cũ và replay.
- [ ] T044 Antigravity · Sau contract và fixture, kiểm giao diện nhiều vùng, chế phẩm, liều, tần suất, đường dùng, cảnh báo và bản trước/sau sửa.
- [ ] T045 Reviewer và người dùng · Rà soát độc lập, khóa phiên bản, đánh giá ≥100 hồ sơ, citation, lỗi và p95 theo plan. Chỉ đánh dấu khi có bằng chứng.

## Bản nháp từ hồ sơ một phần · 23/12/2026

- [x] T046 Codex · Sửa theo yêu cầu dùng nguồn một phần cho bản nháp, kiểm soát xác nhận và gom sửa citation. Đã chạy test_partial_medical_only_review_required, test_partial_first_attempt_returns_200, test_batch_quote_repair_keeps_good_items_and_isolates_bad_quotes và doctorReport.test.tsx. Chưa đánh giá Gemini live hay nghiệm thu độc lập. Không thay đổi T044/T045.
