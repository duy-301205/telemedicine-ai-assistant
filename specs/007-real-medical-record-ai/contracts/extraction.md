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
