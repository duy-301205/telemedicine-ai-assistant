# Data Model — Foundation

| Đối tượng | Thuộc tính và kiểm tra |
| --- | --- |
| Cấu hình DB | `DATABASE_URL` bắt buộc, URL PostgreSQL có driver psycopg và tên DB. Backend kiểm tra cấu trúc khi khởi động và giữ giá trị ở phía máy chủ. Biến môi trường cho phát triển và kiểm thử trỏ đến DB riêng. |
| Kết quả readiness | Mỗi yêu cầu tạo một kết quả tạm. Hai trường `Kết quả readiness.status` (200 và 503) và `Kết quả readiness.code` (chỉ 503) dùng đúng định nghĩa trong [OpenAPI](contracts/readiness.openapi.yaml). Chỉ báo sẵn sàng sau truy vấn thành công. Lỗi kết nối hoặc truy vấn chuyển sang chưa sẵn sàng. Lượt thành công tiếp theo xác nhận phục hồi. |
| Trạng thái kiểm tra trên UI | Trường UI nội bộ `Trạng thái kiểm tra trên UI.trạng thái`. Ban đầu hoặc đang kiểm tra, rồi đến sẵn sàng, DB chưa sẵn sàng hoặc dịch vụ không truy cập được. Lỗi mạng, timeout hoặc phản hồi sai hợp đồng chuyển sang dịch vụ không truy cập được. Lượt gọi mới không dùng trạng thái thành công cũ. |

Không có bảng nghiệp vụ, bản ghi kiểm tra lưu trữ, dữ liệu bệnh nhân hoặc quan hệ dữ liệu. Alembic được khởi tạo cùng cấu hình DB chung. Kiểm tra `upgrade head` trên DB trống cho cấu hình Alembic, kiểm tra readiness độc lập bằng truy vấn thật.
