# Kế hoạch 007 · Duyệt có điều kiện T001–T003

## Kiến trúc và phạm vi

FastAPI sync, Python 3.12/uv, SQLAlchemy Core, PostgreSQL 17.9 và Alembic trong modular monolith. React/TS/PDF.js hiện có. [Audit và lựa chọn](research.md) · [Kiểu và ràng buộc](data-model.md) · [Contract](contracts/extraction.md) · [Gates](quickstart.md).

~~~text
003 upload → private storage → service kiểm quyền và digest → ExtractionDocument
                                 ↓                            ↓
                          Mock theo manifest             Real provider ← CLI
                                                              ↓
                      PDF → ParsedDocument ┬→ text + IDs → Gemini → JSON strict
                                           └→ Index ─────────────→ grounding
                                                             ↓
                                    kiểm ngữ nghĩa → adapter → service → DB
                                                                ↓
                                                   Web + snapshot 005 → 006
~~~

~~~text
backend/app/core/extraction_config.py
backend/app/modules/extraction/
  provider.py, service.py, router.py, fixtures/
  real_ai/
    __init__.py, pipeline.py, pdf_parser.py, document_schema.py
    gemini_provider.py, extraction_schema.py, validation.py, grounding.py
    prompts/extraction_v1.txt
backend/app/db/medical_record_models.py, backend/migrations/versions/
backend/tests/
research/medical_record/
  README.md, scripts/run_extraction.py
  datasets/{development,validation,test}/{pdfs,ground_truth}/, experiments/
frontend/src/features/medical-record/
~~~

Không tạo thư mục trống. CLI dùng module Python từ root theo quickstart, imports backend.app trong CLI sẽ làm trùng namespace nên luôn dùng app.*. CLI gọi validate_pdf trước pipeline, không khởi động app.main. Dùng extractor như thư viện với dữ liệu đã kiểm, không JWT, ORM, storage hoặc biến toàn cục gắn Web.

## P1 · Parser và nguồn

pdf_parser đọc bytes một lần sau kiểm upload. Chặn khi số trang lệch, trang thiếu glyph đọc được, ký tự thay thế/ánh xạ CID lỗi, chữ chồng mơ hồ, ảnh scan kèm ít chữ tiêu đề hoặc thứ tự cột không xác định. Giới hạn đề xuất 40.000 ký tự tổng, không cắt im lặng. Trong T003 từ chối trang ít hơn hai chữ cái, ảnh đơn lớn hơn nửa diện tích viewport, hơn 1.000 cạnh đồ họa hoặc bảng trên 200 ô. Các ngưỡng này là heuristic bảo thủ, có thể bỏ sót scan ghép nhiều ảnh. Nhận tiêu đề theo dấu hai chấm cuối hoặc chữ hoa nhiều từ, chia đoạn khi khoảng cách dọc lớn hơn cỡ chữ. Gom glyph theo baseline và khoảng cách theo cỡ chữ, sắp trên xuống trái sang phải trong cột đơn. Giữ dòng, ngắt đoạn theo khoảng dọc, chỉ tham chiếu tiêu đề thật. Bảng lưới đơn giản theo ô và hàng kèm header, loại chữ bảng khỏi đoạn thường, từ chối ô gộp không giải được. Đo false rejection trên development.

ParsedDocument dựng Index trong D1. Grounding tra từng evidence đúng ID. Tìm nguyên văn duy nhất trước, rồi NFC và gộp trắng với bảng offset gốc. Đếm mọi vị trí kể cả chồng nhau, không fuzzy hoặc chọn đại. Khôi phục nguyên văn từ span, kiểm không sót từ phủ định hay tiêu đề quyết định nghĩa. Hợp box glyph liên tiếp theo D2. Grounding giữ danh sách vùng độc lập. Chỉ tại adapter 003, nếu một mục cần nhiều trang, vùng rời hoặc box bao thêm dòng không liên quan thì báo lỗi nguồn, ghi số mục và FN theo research.md. Giới hạn này giảm recall nhưng giữ một Citation cho 003/005/006. Đo trước khi cân nhắc đa vùng.

Đưa glyph về hệ PDF chưa xoay (đảo transform parser nếu đã xoay), trừ gốc CropBox giao MediaBox, chuẩn hóa x,y từ trái dưới. Với rotation 0/90/180/270 theo chiều kim đồng hồ, ánh xạ bốn góc lần lượt (x,1−y), (y,x), (1−x,y), (1−y,1−x), lấy min/max. Chặn vùng bị cắt, không clamp để che lỗi. Đối chiếu viewport PDF.js với crop lệch gốc, DPR và zoom.

## P2 · LLM và kiểm chứng

extraction_config đọc env theo auth_config.py, validate khi chọn provider. MEDICAL_RECORD_AI_PROVIDER mặc định mock, gemini bắt buộc GEMINI_API_KEY bí mật, GEMINI_MODEL có giá trị, MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST trỏ tới manifest cục bộ ngoài Git theo research/medical_record/README.md. CLI và Web dùng chung bộ kiểm tra, từ chối nếu thiếu, lỗi hoặc chưa duyệt. Thiếu cấu hình Real thì chặn có thông báo an toàn. Không tự thêm digest, không tin filename hay cờ từ client. CLI cùng chính sách. Kiểm lại trước mỗi lần gửi. Chỉ cho phép mẫu đã loại tên, ID, liên hệ và định danh trong văn bản tự do khi chuẩn bị dữ liệu. Nếu nghi ngờ thì chặn, regex không chứng minh khử định danh. Không log prompt, nội dung, response, exception SDK thô, khóa, header hay path. Không bật tracing payload. Chỉ cập nhật .env.example và chuyển env backend qua Compose khi cần.

T004 xác minh lại model ứng viên và Structured Output theo tài liệu chính thức và quyền API thực tế, không hardcode. gemini_provider dùng google-genai, một yêu cầu JSON schema từ extraction_schema cho cả hai trang. Chỉ gửi system instruction, prompt có version, schema, page và block ID với text escape thành dữ liệu, không gửi PDF, hash, tọa độ hay ID nghiệp vụ. Không tools, duyệt web hay truy xuất ngoài. Prompt coi mọi chỉ dẫn trong PDF là dữ liệu, yêu cầu tìm quote trước, không tạo ID, kiến thức ngoài, suy luận thiếu hoặc trả chuỗi suy nghĩ. D2 kiểm strict tại backend trước grounding. validation đối chiếu value và context trong cùng mệnh đề/hàng, nhận diện phạm vi phủ định, thuốc ngừng/đề xuất, chủ thể, nhãn ngày xét nghiệm, liều và thông tin trái nhau theo FR03. Gộp trùng cùng nghĩa và ngữ cảnh, giữ riêng ngữ cảnh khác. Mơ hồ có nguồn thì hiển thị nhãn, trái nguồn thì từ chối. Chuyên gia duyệt quy tắc và nhãn. Không bảo đảm đúng lâm sàng.

pipeline điều phối, dùng monotonic từ nhận xử lý đến kết thúc. MEDICAL_RECORD_AI_TIMEOUT_SECONDS=30, MEDICAL_RECORD_AI_MAX_RETRIES=1 (0–1). Mục tiêu nội bộ p95 25s, dành khoảng 3s parse, 18s lần đầu, tối đa 7s sửa và 2s kiểm/lưu. Áp timeout theo phần còn lại, chặn publish quá hạn, đo cả thời gian thực nếu parser hoặc transport không ngắt ngay. Tắt retry tự động SDK và transport, kiểm số lần HTTP. Retry một lần dùng chung khi lỗi tạm thời, JSON/schema hoặc nguồn sửa được, chỉ khi còn đủ thời gian kể cả Retry-After và backoff có jitter. Nếu tách được nhóm lỗi, yêu cầu lại nhóm đó với toàn ngữ cảnh và mã lỗi, giữ phần tốt, ghép rồi kiểm toàn bộ. Nếu JSON hỏng toàn bộ thì gọi lại đầy đủ. Không retry timeout không rõ trạng thái, key, quota cạn, chặn an toàn hay unsupported. Không cộng timeout mới. MT3 đo end-to-end riêng.

## P3 · Tích hợp

Giữ Protocol.extract và injection provider dùng trong test. Mở rộng ExtractionResult và factory theo cấu hình. Tách validate cấu trúc chung và kiểm fixture pypdf hiện tại. Với Real dùng chứng cứ D1 nội bộ để service so lại ID, page, span và rect, không parse lại. Adapter trả D2. Không ghi raw. Không cho client chọn provider.

1. Kiểm phiên, role hiện hành, quan hệ ca, đúng document trước cache và trước đọc private. ADMIN không có quyền mặc nhiên. Mock giữ giao dịch ngắn cũ, reuse chỉ đúng nguồn. Real dùng khóa không chờ trong process cho một inference toàn worker, cấp token duy nhất dưới mutex, không giữ mutex qua mạng. Chặn cấu hình nhiều worker/replica ở chế độ Real. Không dùng queue. GET chỉ đọc bản đã commit.
2. Trong authorized_case_mutation kiểm lại quyền, đọc identity và snapshot row (source, pipeline_key, updated_at, status hoặc absent), áp cache theo contract. Kết thúc transaction, đọc và xác thực bytes. Kiểm quyền mới trước gửi kể cả retry bằng callback service, đóng connection trước SDK. Handler def chạy thread pool, không block event loop. Giữ slot đến khi SDK thực sự dừng, giải phóng trong finally. Không có writer nền sau timeout. Crash mất slot, GET vẫn là trạng thái đã commit. Không hứa exactly-once khi upstream đã nhận nhưng process chết.
3. Mở giao dịch mới với guard 002/003 kiểm phiên còn hiệu lực, membership, case, document ID, digest, cấu hình và token, khóa lại row theo thứ tự case trước. So snapshot cả khi trước đó chưa có row. Sai quyền bỏ kết quả, sai snapshot bỏ ghi, không trả dữ liệu cũ. Commit thành công hoặc lỗi theo contract, ghi activity đúng một lần cho thao tác, kiểm quyền trước trả dữ liệu. Thu hồi sau gửi không thể thu hồi văn bản đã gửi.
4. reports/sources._medical đặt providerVersion bằng pipeline_key cho Real, Mock vẫn None. Giữ source_fingerprint(snapshot), updated_at và providerId. Khi thay thành công, bản cũ stale, tạo lại theo thao tác 005, không sửa bản cũ hay tự sinh báo cáo. Khi chờ dùng bản đã commit, failed không có facts, giữ readiness theo nguồn ảnh. Generator vẫn preliminary_mock. 006 giữ nguyên liên kết và kiểm current/stale, không đổi Zoom.

## Constitution Check trước và sau thiết kế

I–II và X giữ KPI và tách demo/đo theo SC4, không lấn 008–009. III–V theo FR03–04, D2 và P2–3. VI–VIII chờ duyệt task, contract chung và review độc lập, chỉ xét dependency trực tiếp. IX dùng lại monolith và một pipeline. Chi phí thêm gồm hai thư viện, migration D3 và giới hạn một lượt đồng thời đổi lấy truy vết và an toàn. Nếu cần đa worker phải thiết kế lại claim bền có lease và duyệt hạ tầng riêng. Không có ngoại lệ Constitution.
