# Delta dự kiến so với [OpenAPI 003](../../003-medical-record/contracts/medical-record.openapi.json)

Chưa có hiệu lực. Khi duyệt, đồng bộ bản OpenAPI dùng chung và test runtime trước bàn giao. Giữ GET/POST /api/medical-record/cases/{caseId}/documents/{documentId}/extraction, operationId getExtraction/processExtraction, POST body rỗng, auth và envelope lỗi 002/003.

| Tình huống | Kết quả |
|---|---|
| GET chưa có row | 200 document_id, source theo cấu hình, status not_started |
| GET/POST thành công | 200 document_id, source mock hoặc gemini, status succeeded, groups theo D2. no_fixture chỉ mock, năm mảng rỗng |
| GET failed | 200 document_id, source đã lưu, status failed, error gồm code và retryable, không groups |
| GET cấu hình khác row | Giữ đúng nguồn đã lưu, thêm configured_source và configuration_changed=true để hiện nút chạy lại. Hai trường tùy chọn chỉ xuất hiện cùng nhau khi lệch. Không gọi AI khi GET |
| POST thường | Dùng lại terminal cùng document và nguồn, Real cần cùng pipeline_key. Khi khác, thao tác POST chủ động chạy cấu hình mới. Không force cùng cấu hình. failed được thử sau khắc phục |
| POST Real đang bận hoặc snapshot đổi | 409 EXTRACTION_BUSY hoặc EXTRACTION_STALE, không ghi lỗi. GET trước thử lại. Mock trùng vẫn trả cùng 200 |
| Quyền | Giữ 401/403/404 theo guard, sai ca hoặc mất membership là 404. PDF ngoài danh sách tổng hợp trả 403 EXTRACTION_NOT_ALLOWED trước gửi, không ghi |
| Storage và upstream | 503 STORAGE_UNAVAILABLE, EXTRACTION_UNAVAILABLE (mạng, 5xx, rate limit tạm), EXTRACTION_TIMEOUT có thể thử lại. 503 EXTRACTION_CONFIG (key), EXTRACTION_QUOTA không retry tự động hoặc qua nút cho đến khắc phục |
| Nội dung | 422 UNSUPPORTED_DOCUMENT, 500 INVALID_EXTRACTION (schema, semantic, safety), 500 UNVERIFIED_SOURCE sau ngân sách. retryable=false. Không đổi lỗi upload 003 |

Với lỗi xử lý sau nhận việc, lưu failed trước khi trả lỗi nếu chưa có terminal. Nếu đã có succeeded/no_fixture, giữ nguyên bản cũ và trả lỗi lần mới trên POST, Web hiển thị riêng cùng nhãn cũ. Lỗi DB trả 503 và tải lại. GET bổ sung provenance của kết quả lưu (provider, pipeline, model, prompt, null nếu không biết), stale theo pipeline_key và last_attempt theo D3. POST thất bại khi có terminal chỉ cập nhật last_attempt, không đổi updated_at hay fingerprint của kết quả lưu. Lỗi mới cùng cấu hình không tự làm stale. Web tách nhãn lần thử khỏi kết quả. Không lưu processing. Web thể hiện chờ theo request, sau mất kết nối GET trước, không tự replay POST. Mở lại vẫn thấy bản cũ cho tới khi thay thành công. Không thêm endpoint xóa/thay. Tài liệu không còn hợp lệ thì 404. Không chia sẻ giữa ca cùng digest.

Ví dụ item hợp lệ về hình dạng (tổng hợp, tọa độ minh họa)

~~~json
{"value":"Không sốt","citation":{"document_id":"00000000-0000-4000-8000-000000000001","page":2,"rect":{"left":0.1,"top":0.2,"right":0.3,"bottom":0.24},"source_text":"Không sốt"}}
~~~

CLI nhận đường dẫn cục bộ và output, mã thoát 0 khi thành công, khác 0 kèm mã lỗi an toàn khi thất bại. JSON thành công gồm source, status, groups theo D2 kèm assertion, context và verified từng mục, dùng UUID cục bộ cho citation, metadata theo D3 và thời gian toàn lượt. Không trả metadata nội bộ hay raw qua API. Client Web cập nhật union trước khi bật Real. Báo cáo 005 tiếp tục dùng MedicalFact và SourceProvenance, không đổi schema public.

## FR13 · Đề xuất research, chưa có hiệu lực với API

TrialItem giữ value và citation, thêm additional_citations là danh sách Citation theo thứ tự evidence sau nguồn đầu tiên. TrialFact cũng giữ danh sách này với từng phần tử theo schema Citation của Report. Thiếu danh sách tương đương rỗng. Bỏ field mặc định khi xuất dữ liệu cũ. Không gửi field mới cho consumer cũ hoặc cắt mất nguồn thứ hai.

Cần duyệt version contract 003/005 trước khi tích hợp. Backend kiểm tra cùng tài liệu, digest, quan hệ nguồn và từng rect, lưu trọn bộ vào JSONB sau kiểm thử round-trip. Giữ nguyên snapshot cũ, mock và báo cáo đã xác nhận. Nếu thiếu một vùng bắt buộc thì chặn công bố. Antigravity sau khi chốt schema sẽ bổ sung chọn từng nguồn, chuyển trang và highlight đúng rect trong Viewer và Report. Kiểm thử một nguồn cũ, hai vùng cùng trang, khác trang và nguồn không hợp lệ.

## FR14 · Hợp đồng đã duyệt thay phần thử nghiệm FR13

003 giữ citation, thêm additional_citations tùy chọn cho từng item. Mỗi vùng giữ document_id, page 1-based, source_text và rect chuẩn hóa theo viewport PDF.js đã xoay. source_type vắng mặt tương đương native, ocr phải đối chiếu ảnh. 005 giữ từng vùng trong MedicalFact.additional_citations rồi tạo một EvidenceReference riêng cho mỗi vùng với sourceType, cùng được liên kết qua evidenceIds của một statement. Không sửa snapshot đã xác nhận. Không migration.

Handoff Antigravity sau kiểm tra backend

- Cập nhật type và bộ giải mã API. Duyệt [citation, ...(additional_citations ?? [])] theo thứ tự nguồn. Cho chọn từng nguồn và di chuyển PDF Viewer tới đúng trang, highlight từng rect độc lập. Hiện nhãn OCR và yêu cầu đối chiếu ảnh. Giữ đường dẫn cũ cho mock và dữ liệu lịch sử.
- GET thành công đủ 5 nhóm. Danh sách rỗng mới hiển thị “Chưa có dữ liệu”. UNSUPPORTED_DOCUMENT chỉ trạng thái không đọc được, lỗi provider là xử lý thất bại. UNVERIFIED_SOURCE hoặc INVALID_EXTRACTION cần xác minh lại.
- Sau POST lỗi, GET lại và kiểm last_attempt.partial trước khi hiển thị. Trạng thái của lần thử vẫn failed, partial gồm groups và group_status đủ 5 khóa. documented có nguồn, not_mentioned không đề cập, unverified để trống vì chưa xác minh. Gắn cảnh báo kết quả một phần. Không trộn với groups của bản succeeded trước đó. Không dùng partial tạo Report. Khi chưa có bản thành công, trạng thái chính là failed. Không lưu partial khi lỗi file, quyền, provider, timeout hoặc schema chung.
- Kiểm browser với DEV012, DEV015, DEV019, hybrid hai trang, xoay/zoom, mock, lịch sử và quyền bị thu hồi. Chạy full CI và review độc lập sau tích hợp.

### Checkpoint Backend T034–T038

Từ backend với môi trường local đã cấu hình theo quickstart 002/007, chạy uv sync --locked. Cài Tesseract trên máy local, xác nhận tesseract --list-langs có vie. PowerShell dùng `$env:MT1_OCR='tesseract-vie'` rồi `uv run --locked --env-file ../.env.local python -m app.main`. OCR chỉ đi qua pipeline thật, giữ allowlist và không gửi hồ sơ chưa được duyệt. Web dùng mock để tránh gọi Gemini.

Fixture trong backend/app/modules/extraction/fixtures gồm synthetic_case_primary.pdf và synthetic_case_rotated_crop.pdf. Dùng đúng byte để mock nhận SHA. Kiểm frontend/e2e/medical-record.spec.ts và report-generation.spec.ts. Mock GET theo backend/tests/test_medical_extraction.py::test_negated_fact_survives_http_reload_and_report và test_fr14_ocr.py cho partial, hai trang, OCR, nhiều evidenceIds. DEV012/015/019/023/024 chỉ có cục bộ, có thể tái tạo bằng prepare_dev.py trong workspace mới. Không đưa raw hoặc allowlist vào Git.

### Hồ sơ nhiều trang

Upload lưu một PDF hợp lệ tối đa 10 MiB mỗi ca, không áp trần số trang. Citation phải thuộc đúng tài liệu và nằm trong 1..page_count. Upload thành công chỉ xác nhận lưu file. Parser duyệt toàn bộ trang để tạo payload và giữ số trang kể cả trang trắng. Không tự lấy một phần đầu PDF. Quá ngân sách 40.000 ký tự hoặc bố cục không đọc được trả UNSUPPORTED_DOCUMENT. Deadline chung mặc định 30 giây, OCR cục bộ tối đa 10 giây mỗi lần chạy engine. Hủy khi hết hạn, dừng worker ở ranh giới trang. Không bảo đảm ngắt tức thì trong một lời gọi thư viện. Không có quy đổi cố định giữa ký tự và token.

Chỉ kết quả đủ nhóm qua kiểm tra mới được công bố thành công. Điều này không chứng minh AI phát hiện mọi dữ kiện. Phản hồi bị cắt không hợp lệ. Nếu last_attempt.partial tồn tại thì hiển thị riêng nhóm đã kiểm và trạng thái chưa xác minh, không dùng làm nguồn Report. Timeout hoặc lỗi provider không đồng nghĩa thiếu dữ liệu. Giữ bản thành công cũ nếu tái xử lý lỗi. Phạm vi đo p95 MT3 vẫn tối đa hai trang và một phim.

### FR17 · T043 đã duyệt, Backend bật riêng bằng MT1_FR17=1

Giữ endpoint, groups, value, citation và additional_citations. Giữ value hiển thị có ngữ cảnh cho client cũ. Thêm metadata tùy chọn cho item mới gồm assertion, subject, time, warning_codes và thuộc tính theo nhóm. Thuốc có status, formulation, dose, frequency và route. Dị ứng có reaction. Mốc xét nghiệm có event và test_name. Không suy ngược metadata từ chuỗi của bản cũ.

Mở rộng last_attempt.partial.group_status thêm partial. documented và partial phải có item, unverified và not_mentioned phải rỗng. Cho phép một nhóm partial ngay cả khi bốn nhóm còn lại không có lỗi. Nếu không có nhóm partial thì cần ít nhất một nhóm documented và một unverified. Bổ sung page_issues gồm số trang, degraded hoặc unreadable và mã lý do an toàn. Khi thiếu trang chưa biết số, dùng cờ missing_pages, không tạo số trang giả. Áp dụng bảng quyết định FR17. Không trả raw, lỗi SDK hay nội dung item bị loại.

Lượt partial giữ riêng với bản thành công trước. UI hiển thị riêng, không trộn nguồn giữa các lần. Ưu tiên bản hoàn chỉnh. Nếu chỉ có partial, báo cáo sơ bộ dùng item có nguồn không bị cảnh báo, ghi nhóm và trang thiếu vào checklist. Chốt bản bác sĩ yêu cầu ghi chú và partialReviewed=true. Chỉ gộp trùng khi mọi thuộc tính sự kiện khớp, giữ toàn bộ vùng trích dẫn hợp lệ. Dùng JSONB hiện có, không sửa dữ liệu cũ. Snapshot 005 nhận metadata nếu có. Giữ nguyên quy trình lưu bản bác sĩ và xác nhận.

#### Bàn giao T044 cho Antigravity

- Dùng [OpenAPI 003](../../003-medical-record/contracts/medical-record.openapi.json) và [fixture GET giả lập](fr17-partial.example.json). Fixture dùng tọa độ của synthetic_case_primary.pdf, giả lập trang 2 degraded để kiểm UI. Khi mock cho ca mới thay đồng bộ document_id của kết quả và các nguồn.
- Cập nhật frontend/src/features/medical-record/apiClient.ts. metadata có thể vắng trên bản cũ, thuộc tính trống có thể bị lược. Giữ value để hiển thị tương thích, không ghép lại phủ định hoặc thêm trạng thái hai lần. Hiển thị warning_codes bằng tiếng Việt.
- POST và GET trả 200 với status partial khi chỉ có kết quả một phần. Giữ last_attempt.partial và mã lý do trong JSONB. Nếu có bản thành công cũ, giữ status succeeded cùng dữ kiện cũ. Lỗi không có dữ kiện dùng được vẫn trả lỗi. Gom item sai schema hoặc quote có giá trị nhận diện vào tối đa một lần sửa trong deadline chung.
- Với nguồn OCR, khi câu trích khớp duy nhất và vùng ký tự chỉ cần mở rộng thêm dấu câu sát cạnh chữ, citation giữ dấu câu gốc và tô đúng vùng từ OCR. Cắt chữ, số, ký hiệu liều hoặc so khớp mơ hồ vẫn bị từ chối.
- Test cả nhóm partial có item và unverified rỗng. Hiển thị page_issues, không kết luận thiếu bệnh khi trang lỗi. Mở lần lượt citation và additional_citations theo đúng trang, nguồn OCR và vùng gốc. Test 2 vùng khác trang, thuốc ordered có đường dùng, giữ bản cũ sau lỗi, báo cáo chỉ lấy bản thành công. Không gọi Gemini thật khi kiểm UI bằng fixture.
