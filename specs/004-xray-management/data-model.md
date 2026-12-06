# Data Model — 004 X-ray Management

## Ảnh hiện hành

Bảng dự kiến xray_images gồm id UUID (PK, bất biến), case_id (FK medical_cases, UNIQUE), uploaded_by (FK tài khoản theo chuẩn 003), uploaded_at, pa_confirmed (true), source_media_type (PNG/JPEG), source_size_bytes và source_sha256, source_orientation (1–8), width và height sau orientation, stored_size_bytes và stored_sha256. Storage key suy ra từ UUID trong root riêng. MIME lưu/trả ảnh là image/png. CHECK kích thước nguồn 1..10 MiB, width/height 1..8.192, tích chiều rộng/cao ≤16.777.216 và stored bytes 1..80 MiB. Lưu digest SHA-256 theo cùng biểu diễn của 003. Public metadata dùng kích thước byte và MIME stored rendition, kích thước pixel chuẩn và provenance nhập ảnh.

Replace xóa row cũ và insert row mới trong cùng giao dịch khi ảnh chưa có analysis. PK mới làm ID cũ không còn hiệu lực. Unique case_id bảo đảm một ảnh hiện hành ngay cả khi có caller sai. Không cascade để lách latch hoặc cam kết về lịch sử.

## Phân tích hiện hành

Bảng xray_analyses dành riêng, image_id PK/FK tới xray_images, ON DELETE RESTRICT. Không có row nghĩa là not_started. Row chứa status, attempt_id UUID, started_at, finished_at, provider_id, provider_version, predictions JSONB, error_code và retryable. FK ngăn orphan và cùng với service latch ngăn replace sau start. Dùng JSONB cho danh sách đúng ba dự đoán và ROI bảo toàn đơn vị atomic như pattern kết quả trích xuất 003. Bảng con theo nhãn/ROI sẽ nhiều join và constraints hơn trong khi 005 chỉ cần đọc kết quả nguyên khối. Nếu use case sau cần truy vấn xuyên ca, nâng thiết kế qua feature riêng.

CHECK lifecycle chỉ cho phép in_progress, succeeded, no_fixture, failed. In_progress có latch và attempt ID, không có finished_at, error hoặc predictions. Mọi terminal state có finished_at. Chỉ succeeded có predictions và chỉ failed có error_code/retryable. Provider identity/version không rỗng. Service/Pydantic kiểm sâu JSONB: đúng ba nhãn duy nhất, score hữu hạn [0,1], ROI ID duy nhất toàn kết quả, box đúng miền và dimensions/basis khớp ảnh. API trả từng prediction kèm danh sách ROI, hệ x/y gốc trên trái của PNG đã định hướng. Feature 005 phải đọc theo trường provider và lifecycle.

| Từ | Điều kiện | Sang |
| --- | --- | --- |
| not_started | Run đã qua authorization/validation, commit dưới khóa ca | in_progress, cấp attempt ID |
| in_progress | Provider hoàn tất, ghi theo đúng attempt và quyền hiện hành | succeeded / no_fixture / failed |
| in_progress | Process chết, hoàn tất mất quyền hoặc không thể xác định kết quả sau commit | Khi xác minh không còn attempt đang chạy, recovery có điều kiện chuyển failed với lỗi retryable, hoặc giữ trạng thái cuối đã commit |
| failed retryable | Retry tường minh và được phép, cùng ảnh | in_progress, cấp attempt ID mới |
| succeeded / no_fixture | Gọi lại | Trả bản đã lưu |

Dùng registry active attempts trong một worker, đăng ký khi giữ khóa ca, trước start commit, và dọn trong finally khi lượt chạy đã rời provider/finalize. Khi restart, thực hiện recovery độc quyền trước phục vụ request. Trong process đang phục vụ, GET analysis hoặc POST kế tiếp sau khi kiểm scope sẽ kích hoạt reconcile nội bộ nếu thấy in_progress không có trong registry. Tác vụ recovery dùng khóa ca và so lại đúng image ID, attempt ID, trạng thái và registry trước khi ghi failed/PROCESSING_INTERRUPTED có thể retry. GET không khởi chạy provider. Khi DB chưa sẵn sàng đọc trạng thái, giữ row để thử reconcile ở yêu cầu hợp lệ tiếp theo. Nếu finalize gặp commit mơ hồ, đọc lại dưới khóa ca, giữ terminal state đã commit hoặc recovery theo điều kiện trên. Fixture lỗi không retry qua client cho đến khi maintainer sửa fixture và phục hồi khả năng retry theo thao tác bảo trì được kiểm soát. Không xóa latch. Request trùng gặp in_progress trả trạng thái đang chạy.

## Audit

Dùng cơ chế sự kiện hiện có, thêm action upload, replace, content_read, analyze, retry. Lưu actor, thời điểm, outcome và ID theo allowlist. Bổ sung cột UUID nullable case_id, xray_image_id, previous_xray_image_id cho audit_logs và mở rộng ck_audit_action cùng allowlist service. Giữ cột trống cho dữ liệu lịch sử 002/003. ID snapshot không dùng FK vì ảnh cũ bị thay, và chỉ ghi ID sau khi scope đã được xác minh. Với replace thành công, lưu ID ảnh trước và sau. Audit endpoint 002 giữ DTO hiện hành. Không ghi payload, tên gốc, digest, đường dẫn, token, dữ liệu bệnh nhân, score hoặc ROI. Audit thao tác ghi thành công cùng giao dịch nghiệp vụ khi có thể, sự kiện từ chối/lỗi theo kênh hiện có. Không audit thao tác viewer.

## Migration

Revision dự kiến 0004_xray_management, down_revision 0003_medical_record. Tạo ảnh trước analysis, khai báo ràng buộc và chỉ mục theo FK sử dụng, cập nhật allowlist audit nếu cần. Không đổi dữ liệu 002/003. Downgrade kiểm bảng X-ray và audit X-ray trống, dừng rõ nếu tồn tại dữ liệu. Chỉ thử downgrade trên DB cô lập. Tệp ngoài DB do quy trình maintenance xử lý, migration không tự xóa.
