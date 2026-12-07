# Research: Report Generation

## Nguồn, grounding và generator

- **Quyết định** — Projection thuần đọc nguồn 003/004 đã commit theo ca. Bộ tạo thuần dùng DTO snapshot, xuất cùng nội dung theo cùng đầu vào và phiên bản. Chỉ dùng nhóm hồ sơ có citation hợp lệ và điểm Mock có nguồn hợp lệ. Checklist dùng bảng quy tắc phiên bản hóa theo thiếu, chưa xử lý hoặc chưa xác minh.
- **Lý do** — 003 lưu extraction theo document và cập nhật khi retry, chưa có provider version/attempt ID có thể truy vết. Giữ document ID, digest, update marker, dữ kiện/citation và ghi version không khả dụng. 004 có image ID, attempt ID và provider identity/version. Thay ảnh trước phân tích có thể xóa nguồn cũ. Snapshot giữ dữ kiện, định danh và vị trí, không nhân bản PDF/PNG. Không lấy trạng thái in_progress của 003 khi không có bằng chứng persisted.
- **Phương án khác** — Liên kết dữ liệu sống làm lịch sử thay đổi. Sao chép toàn bộ file tăng dữ liệu nhạy cảm. LLM thật ngoài phạm vi.

## Tính nhất quán, quyền và audit

- **Quyết định** — Tận dụng `authorized_case_mutation`, khóa identity trước rồi khóa ca. Kết quả 003/004 và membership đã dùng cùng khóa. Chụp nhanh, tạo ngoài khóa, kiểm lại trước công bố. Unique key theo snapshot hash và phiên bản bộ tạo, một pointer hiện hành mỗi ca. Source token là validator cho snapshot, không cấp quyền.
- **Lý do** — Dùng lại đúng bản trong retry hoặc race, chặn nguồn và quyền đã đổi. Không giữ khóa lúc tạo hoặc render PDF. Không gọi đường đọc 004 có thể tự recovery và lồng khóa. Audit thành công commit cùng mutation; fail/deny ghi an toàn sau rollback. Khi thêm report events, cập nhật allowlist, schema/migration và màn audit liên quan; dùng report ID riêng, không mượn image ID. Giữ retention 90 ngày theo 002.
- **Phương án khác** — Giữ khóa xuyên suốt dựng nội dung có thể làm chậm thao tác nguồn. Queue tăng chi phí vận hành. Chỉ kiểm fingerprint phía frontend không xử lý revoke hoặc race.

## Xuất PDF và JSON

- **Quyết định** — ReportLab mã nguồn mở (BSD), Platypus và Noto Sans static TTF (OFL 1.1). Dùng Regular/Bold có quyền phân phối, đóng gói font và license với bản triển khai, xác minh artifact nguồn/hash khi triển khai. Dùng cùng DTO cho JSON và PDF, chuẩn hóa Unicode NFC để trình bày, escape nội dung cho Paragraph và phân trang tự động. Xuất attachment trong bộ nhớ, tên từ UUID phiên bản, không dùng trường nhận diện bệnh nhân cho filename.
- **Lý do** — ReportLab hỗ trợ Python 3.12, Unicode và nhúng TrueType, có wheel thuần Python. Font đóng gói cho phép Windows/Linux dùng cùng glyph và CI dựng tài liệu không phụ thuộc font cài sẵn hay tải runtime. Văn bản nằm trong PDF dưới dạng text, có thể kiểm đọc lại. [ReportLab PyPI](https://pypi.org/project/reportlab/) · [Fonts](https://docs.reportlab.com/reportlab/userguide/ch3_fonts/) · [Noto OFL](https://github.com/notofonts/latin-greek-cyrillic)
- **Phương án khác** — Browser print khó bảo đảm cùng nội dung và phân trang. WeasyPrint cần kiểm thêm phụ thuộc native. Lưu PDF dài hạn tạo thêm dữ liệu cần kiểm quyền và vòng đời.
- **Bằng chứng cần thu khi triển khai** — Lock dependency và license, render trên Windows/Linux với fixture tiếng Việt có dấu trên hơn hai trang, trích văn bản đối chiếu JSON và kiểm render trực quan. Kiểm trang, overflow, marker version/time, provenance và warning. Xử lý lỗi an toàn nếu font thiếu hoặc projection đổi trước khi phát hành.

## Workspace và bàn giao

- **Quyết định** — Dùng tab theo ca và viewer 003/004 đã có. API cung cấp trạng thái mở bằng chứng riêng với dữ liệu bất biến, tránh đoán bằng link hoặc ảnh hiện tại. Export bằng fetch xác thực và thu hồi blob URL.
- **Phương án khác** — Màn hình độc lập hoặc tải công khai làm tăng bề mặt quyền và tách ngữ cảnh ca. Zoom và review bản bác sĩ thuộc Feature 006.
