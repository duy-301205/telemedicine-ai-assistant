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
