# Căn cứ thiết kế · 007

## Audit tại acb5b4dacd7d07450ea23c56788cd805e453ab59

PROJECT.md dòng 34–39 và tasks từng feature đồng thuận 001–005 đã đóng. 006 còn T021–024 (OAuth thật, Zoom live, nghiệm thu, closure), độc lập với thử MT1. 009 giữ nghiệm thu nghiên cứu toàn hệ thống. Không suy ra CI của HEAD từ các PR cũ.

| Bằng chứng trong repo | Kết luận và hệ quả |
|---|---|
| backend/app/modules/documents/{router.upload_document,validation.validate_pdf,service.save_upload,storage.PrivateStorage} | Stage giới hạn byte, pypdf strict kiểm mã hóa, số trang, hình học, lưu private và metadata. _require_empty_slot chặn PDF thứ hai. read_document_bytes so SHA-256. Không thêm upload hay thay/xóa. |
| extraction/provider.py và fixtures/manifest.json | ExtractionDocument đã có bytes. Mock tra hai digest primary và rotated_crop, kiểm path và digest JSON, ngoài danh sách trả no_fixture. Giữ nguyên fixture. |
| extraction/service.py, router.py và app/db/medical_record_models.py | _DEFAULT_PROVIDER, _validate_result, _format_row, _upsert_extraction, Literal và CHECK đều ràng buộc mock. GET thiếu row là not_started. POST sync giữ authorized_case_mutation và khóa row khi có, tái dùng mọi succeeded/no_fixture, commit failed trước HTTP lỗi. Không có processing bền. _validate_citation chỉ kiểm chuỗi nếu trang có chữ, không chứng minh đúng vùng. |
| specs/003-medical-record/{spec.md,plan.md,data-model.md,contracts/medical-record.openapi.json}, backend/tests/test_medical_extraction{,_contract}.py | Request rỗng, một kết quả, lỗi một mục hỏng toàn bộ. Test khóa đồng thời, thu hồi quyền, retry, NaN, runtime và OpenAPI. Giữ hành vi Mock, bổ sung kiểm riêng cho Real. |
| frontend/src/features/medical-record/{apiClient.ts,StructuredRecordPanel.tsx,PdfViewer.tsx,citation.test.tsx} | Union và nhãn/nút cố định Mock AI. Viewer nhân rect với kích thước CSS sau getViewport. Thay client và panel, kiểm lại viewer. |
| backend/app/modules/reports/{sources,service,schemas}.py và consultations/report_service.py | _medical đổi snake_case sang MedicalFact và Citation camelCase, providerId lấy từ DB, providerVersion hiện None. source_fingerprint chi phối stale và reuse, nguồn ảnh valid vẫn cho tạo báo cáo. 006 kiểm current, stale và readiness trước xác nhận. |

## Nguồn ngoài và tương thích

- [pdfplumber](https://github.com/jsvine/pdfplumber) MIT, thử trên 3.12, hỗ trợ chars, extract_words, bảng, phù hợp PDF số. [Dependencies stable](https://github.com/jsvine/pdfplumber/blob/stable/requirements.txt) gồm pdfminer.six==20260107, Pillow>=13.0.0 và pypdfium2>=5.15.2. Pillow 13.0.0 đang khóa phù hợp. pypdf 7.2.0 giữ vai trò kiểm upload. So vùng với [PDF.js PageViewport](https://github.com/mozilla/pdf.js/blob/master/src/display/display_utils.js) và quy ước 003, không giả định trục parser giống viewport.
- [Gemini API](https://ai.google.dev/gemini-api/docs), [danh mục](https://ai.google.dev/gemini-api/docs/models) và [model card](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash) liệt kê gemini-3.8-flash ổn định, có Structured Outputs. Chọn làm ứng viên cấu hình thử, kiểm lại quyền truy cập, vòng đời, giá và quota trước smoke. Chưa có bằng chứng tiếng Việt, tốc độ hay chi phí trên bộ này. [Structured Output](https://ai.google.dev/gemini-api/docs/structured-output) hỗ trợ tập con JSON Schema và Pydantic. Dùng schema nông, kiểm lại ngữ nghĩa tại máy chủ.
- [google-genai upstream](https://github.com/googleapis/python-genai/blob/main/pyproject.toml) Apache-2.0, Python ≥3.11, Pydantic ≥2.12.5 và <3 tương ứng 3.12 và 2.14.4 hiện có. Chú ý httpx2 là package khác httpx 0.28.1 trong dev. Nhánh upstream có thể khác bản phát hành. T001 đã khóa pdfplumber 0.11.11. SDK chưa cài, T004 kiểm release. Tham chiếu [SDK](https://pypi.org/project/google-genai/) và [parser](https://pypi.org/project/pdfplumber/), dependency bắc cầu, wheel Windows/Linux và giấy phép PDFium khi phân phối. Nếu xung đột không tự nới pin.
- [Điều khoản Gemini](https://ai.google.dev/gemini-api/terms) cấm thực hành lâm sàng và tư vấn y tế. Nội dung dịch vụ miễn phí có thể dùng để cải thiện sản phẩm và được người xem xét. Dịch vụ trả phí có chính sách sử dụng dữ liệu khác, vẫn có rủi ro lưu giữ và không gỡ giới hạn mục đích. Chỉ demo nghiên cứu tổng hợp không định danh. Không có đường chuyển sang bệnh nhân thật trong 007.

## Protocol đề xuất cần chuyên gia và người dùng duyệt trước đo

5–10 PDF development do người dùng tạo. Mỗi PDF có nhãn category, value gốc, assertion, chủ thể, thời gian/liều nếu có, page, source_text, missing theo nhóm và rect khi đo vị trí. Bao phủ mẫu quickstart. Tách theo ca và họ biến thể, kiểm trùng digest và gần trùng giữa development/train, validation, test. Chuyên gia duyệt nhãn, phân xử bất đồng. Khóa manifest, phiên bản, prompt, quy tắc và ngưỡng trên validation trước ≥100 hồ sơ test độc lập. Không chỉnh rồi đo lại trên test cũ.

Đơn vị là một fact trong ca và nhóm. Ghép một-một tối đa theo NFC, gộp khoảng trắng, cùng giá trị, phủ định, chủ thể, thời điểm và liều có nghĩa. Chỉ dùng bảng tương đương đã duyệt. Tách nhãn hiển thị trước ghép. Dư hoặc trùng tính FP, thiếu tính FN, sai ngữ cảnh tính cả hai. Nhóm thiếu đúng thống kê riêng, không cộng TP. Mọi gold bị mất vì từ chối hoặc lỗi vẫn tính FN.

P=TP/(TP+FP), R=TP/(TP+FN), F1=2TP/(2TP+FP+FN) từng nhóm. Micro cộng đếm trước, macro trung bình F1 nhóm có mẫu số, ghi N/A và số nhóm loại. Báo cả hai, chốt phép tổng hợp F1 trường với người dùng trước test. Coverage = mục có nguồn hợp lệ / mục công bố. Accuracy = mục có nguồn đúng nội dung, trang và vùng theo trọng tài / mục có citation. Khi có rect chuẩn, đề xuất IoU ≥0,5 cùng trang kèm đúng nghĩa, khóa trước test. Thiếu chuẩn phải đánh giá thủ công hoặc ghi chưa đo. Báo riêng tỷ lệ nhóm thiếu đúng, hồ sơ unsupported / đầu vào, ứng viên bị loại vì nguồn / ứng viên và lỗi API / lượt gọi. Mẫu số 0 ghi N/A. Lưu p50/p95 thời gian, token vào/ra kể cả retry khi có, chi phí theo biểu giá tại lần đo và môi trường.

M4 dùng pipeline chính. Sau MVP so M2 văn bản phẳng, M3 văn bản có ID bỏ bước kiểm, cùng split/model/budget. M1 gửi PDF trực tiếp chỉ là đối chứng tương lai cần duyệt riêng, bị cấm trong 007. Không đưa đầu ra đối chứng lên Web.
