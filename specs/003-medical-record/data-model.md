# Data Model — Feature 003

## Ca bệnh và tài liệu

| Bảng | Trường và constraint |
| --- | --- |
| medical_cases | id UUID do server sinh, PK và mã hiển thị; created_at TIMESTAMPTZ NOT NULL. created_by_user_id và responsible_doctor_id, đều UUID NOT NULL FK → users.id, RESTRICT. Index (created_at, id) cho cursor và (responsible_doctor_id, created_at, id) cho danh sách theo người phụ trách. |
| medical_case_members | case_id UUID FK → medical_cases và user_id UUID FK → users, PK (case_id, user_id), RESTRICT; granted_by_user_id UUID FK → users, granted_at TIMESTAMPTZ NOT NULL. Index (user_id, case_id) cho danh sách lọc theo actor. Một hàng biểu thị quyền hiện hành. Thu hồi xóa hàng trong giao dịch có audit. |
| medical_documents | id UUID PK; case_id UUID NOT NULL UNIQUE FK → medical_cases; original_filename TEXT NOT NULL; size_bytes INTEGER CHECK 1–10485760; page_count SMALLINT CHECK 1–2; content_sha256 CHAR(64) từ byte lưu; uploaded_at TIMESTAMPTZ NOT NULL. Mọi trường bắt buộc. Storage key là tên phẳng suy ra từ document ID, không nhận từ request. |
| medical_extractions | document_id UUID PK/FK → medical_documents; source TEXT NOT NULL với CHECK mock ở giai đoạn này; status CHECK succeeded, no_fixture, failed; groups JSONB chỉ có nội dung khi succeeded; error_code chỉ tồn tại khi failed; updated_at TIMESTAMPTZ NOT NULL. Dùng CHECK cho tổ hợp trạng thái/payload và kiểm cấu trúc kết quả toàn phần ở tầng ứng dụng. |

Ca có 0 hoặc 1 tài liệu. Tài liệu có 0 hoặc 1 kết quả hiện hành. Không có API chỉnh sửa, xoá hoặc thay file. Kết quả có các mục lồng nhau và citation trong JSONB vì đọc cả panel theo tài liệu, không truy vấn độc lập theo mục. API không công bố storage key hoặc digest. FK ngăn bản ghi mồ côi; không dùng cascade để xoá PDF ngoài một quy trình storage.

## Migration

Assignment và membership áp dụng [ma trận quyền](plan.md#resource-authorization-d1d6). Dùng User, UUID, timestamp UTC, engine và vòng đời database session hiện có. Service kiểm role/status của bác sĩ phụ trách lúc tạo và của người nhận lúc cấp. Không tạo membership cho chính bác sĩ phụ trách. Tạo ca do STAFF và membership khởi tạo phải commit cùng nhau. Bộ chọn chiếu users.id, users.display_name, users.role; lọc users.status=ACTIVE và phân trang UUID. Thay đổi role và trạng thái không sửa assignment hoặc membership.

Thiết kế revision kế tiếp dùng down_revision `0002_auth_user_management`. Upgrade tạo bảng ca → thành viên và tài liệu → kết quả. Không backfill dữ liệu Foundation. Kiểm upgrade từ DB sạch và từ head Authentication, xác nhận Alembic chỉ có một head. Downgrade đảo thứ tự và chỉ thử trên DB cô lập. Migration không đụng file. Nếu đã ghi audit action 003, downgrade phải dừng trước khi thu hẹp CHECK audit. Bảo toàn audit và dùng quy trình snapshot được duyệt nếu cần rollback có dữ liệu. Rollback demo có dữ liệu cần người dùng duyệt snapshot và khôi phục DB/volume cùng nhau.

Revision 0003 cũng từ chối downgrade khi còn ca bệnh. Guard kiểm audit và ca trước khi bỏ bảng hoặc thu hẹp CHECK. Model 003 có metadata riêng, tham chiếu trực tiếp bảng User hiện có và dùng cùng engine PostgreSQL. Revision mở rộng CHECK audit. Việc phát sinh sự kiện nghiệp vụ và đồng bộ enum phía đọc thuộc T007.

## Nhất quán giữa file và database

1. Xác thực và kiểm quyền upload trên ca trước khi đọc body. Giới hạn byte, kiểm PDF và ghi staging có tên riêng bằng thao tác tạo độc quyền. Dùng root cục bộ đã cấp quyền, staging cùng filesystem, không đi theo symlink/reparse point. Từ chối cấu hình root sai. Kiểm tra tên gốc để hiển thị an toàn.
2. Mở giao dịch ngắn, khoá hàng ca bằng FOR UPDATE, kiểm tra lại tài liệu đã tồn tại; khi có thì trả 409 và giữ bản hiện hành. Flush INSERT để kiểm constraint. Flush/sync staging và publish tên cuối nguyên tử bằng hard link tạo độc quyền trên filesystem hỗ trợ. Giữ staging đến khi biết kết quả transaction để so sánh danh tính file khi cleanup. Đồng bộ metadata thư mục nơi hệ điều hành hỗ trợ. Commit sau khi file cuối khả dụng. Kiểm khả năng publish trên volume trước khi triển khai demo.
3. Lỗi trước commit hoặc rollback xác định thì dọn đúng file do lượt đó tạo và rollback. Nếu kết quả commit chưa rõ, giữ tên cuối và chỉ dọn khi đã đối chiếu trên kết nối DB mới sau khi giành lại khóa hàng ca. Khi DB chưa truy cập được, giữ file để đối soát offline. Quét file mồ côi chỉ khi đã dừng ghi và DB khả dụng. Không cấp link đọc khi chưa có bản ghi commit.
4. Nếu file của bản ghi đã commit không đọc được, endpoint trả lỗi retryable và không dò file khác. Giữ metadata để đối soát và khôi phục đúng file. Mất response upload thì Web tải lại chi tiết trước khi gửi lại; nếu đã có hồ sơ, hiển thị hồ sơ hiện tại. 409 tuyệt đối không ghi đè.

Thứ tự khóa khi ghi theo 002: user liên quan theo UUID → session → ca → tài liệu. Grant/revoke và upload/xử lý mock cùng dùng khóa hàng ca trước khi đổi trạng thái, đọc lại quyền sau khi giữ khóa. Ghi audit tạo ca/cấp/thu hồi cùng transaction thay đổi và rollback nếu audit bắt buộc thất bại. Xử lý PDF và hash trước giao dịch upload ngắn; xác thực và kiểm quyền ban đầu trước khi đọc body.

## Provider, fixture và kết quả

Giữ document_id dưới dạng FK quan hệ và dùng JSONB cho năm nhóm cùng citation vì đơn vị đọc, validate và cập nhật là cả kết quả. Bảng riêng cho từng trường/vùng sẽ cần join và ràng buộc thứ tự mà 003 chưa dùng. 004 có thể tham chiếu ca, 005 đọc kết quả theo tài liệu và 007 thay provider qua interface; thiết kế này chưa tạo bảng, route hay lifecycle cho các feature đó.

Provider nhận tài liệu bất biến gồm document ID, digest, số trang và quyền đọc file qua service. Kết quả trung gian gồm nguồn, outcome và nhóm với citation; adapter Mock đọc manifest fixture PDF/JSON tổng hợp có digest và phiên bản fixture. Backend xác minh digest và byte, validate nhóm, tài liệu, số trang, bounds, nội dung nguồn và giữ kết quả ở đúng tài liệu. JSON fixture dùng tham chiếu digest cho tài liệu, service gắn document ID sau đối chiếu; không thay tham chiếu sai thành ID đúng. Bộ fixture bao phủ ít nhất một mục cho mỗi nhóm và một nhóm thiếu. Có file text, file ảnh, vùng trên trang 2, trang quay hoặc crop, file ngoài fixture, và dữ liệu citation sai để kiểm các nhánh.

Khi chưa có row, GET trả not_started. POST giữ khoá hàng tài liệu khi gọi Mock cục bộ và lưu nguyên tử một kết quả: succeeded (đủ năm nhóm), no_fixture (năm nhóm trống khi serialize), hoặc failed (không groups). Hai POST cùng tài liệu được tuần tự hóa; kết quả succeeded/no_fixture trả lại khi retry. Kết quả failed có thể thử lại. Khi provider lỗi thì commit failed rồi trả lỗi; nếu DB cũng lỗi, trả 503 và GET phản ánh trạng thái đã commit gần nhất. Trạng thái đang xử lý là request Web đang chờ, không lưu trong DB. Cách giữ khóa này dành cho Mock cục bộ; tích hợp AI thật sẽ đánh giá vòng đời xử lý riêng.

| Khóa JSON | Nhãn |
| --- | --- |
| symptoms | Triệu chứng |
| medical_history | Tiền sử |
| medications | Thuốc |
| allergies | Dị ứng |
| test_times | Thời điểm xét nghiệm |

Trong kết quả công bố, mỗi nhóm là danh sách mục; mảng rỗng hiển thị “Chưa có dữ liệu”. Mỗi mục gồm value nguyên nghĩa với hồ sơ và citation gồm document_id, page tính từ 1, rect và source_text. Fixture được đối chiếu thủ công với vùng nguồn; service kiểm toàn bộ nhóm và hình học, không chạy OCR/LLM để suy ra nội dung nguồn. Citation lỗi làm hỏng cả kết quả.

Kiểu dùng chung là ExtractedItem, Citation và SourceRect theo OpenAPI. Rect dùng left/top/right/bottom tương đối [0,1], gốc trên trái vùng hiển thị của trang (CropBox giao MediaBox và áp dụng intrinsic rotation, cùng PDF.js getViewport). Bắt buộc left < right, top < bottom, số hữu hạn. Khi render, nhân các cạnh với chiều rộng/cao CSS của đúng viewport, không nhân DPR. Khi chọn citation, đợi trang đích render xong mới đánh dấu và tính lại vùng theo viewport khi đổi độ phóng đại hoặc kích thước hiển thị.
