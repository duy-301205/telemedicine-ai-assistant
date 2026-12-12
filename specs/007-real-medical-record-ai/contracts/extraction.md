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
