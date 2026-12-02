# Telemedicine AI Prototype Constitution

## Core Principles

### I. Phạm vi, mục tiêu và KPI

Mỗi spec và kế hoạch nghiệm thu phải tuân thủ phạm vi, MT1, MT2, MT3 và toàn bộ KPI
trong `PROJECT.md`. Giữ nguyên ngưỡng, cách đo và điều kiện nghiệm thu đã giao.

### II. Giới hạn tính năng

Chỉ đặc tả và triển khai chức năng trong phạm vi được duyệt. Hạng mục tùy chọn trong
`PROJECT.md` phải được người dùng phê duyệt trước khi đưa vào kế hoạch.

### III. Vai trò hỗ trợ của AI

AI chỉ hỗ trợ bác sĩ chuẩn bị hội chẩn bằng báo cáo sơ bộ và checklist. Bác sĩ duyệt
nội dung. AI không đưa ra chẩn đoán xác định hoặc chỉ định điều trị.

### IV. Truy vết thông tin trích xuất

Mỗi thông tin trích xuất hiển thị phải có vị trí nguồn hoặc trạng thái “Chưa có dữ liệu”.
Không suy diễn để điền trường thiếu.

### V. Bảo vệ dữ liệu và tính trung thực

Tuân thủ quyền truy cập và giấy phép. Cấm để lộ dữ liệu y tế, đưa dữ liệu hạn chế lên Git
hoặc gửi dữ liệu nhạy cảm ra ngoài khi chưa được phép. Tách train, validation và test
để ngăn data leakage, khóa ngưỡng trên validation trước khi chạy test. Cấm bịa số liệu
thực nghiệm hoặc ghi PASS khi thiếu bằng chứng.

### VI. Phát triển theo đặc tả

Mỗi feature phải có spec, plan và các task nhỏ, với tiêu chí nghiệm thu và kiểm thử
tương ứng. Chỉ triển khai task đã được giao và ở trạng thái Ready.

### VII. Phân công và API contract chung

Codex phụ trách Backend, AI, Database và API. Antigravity phụ trách Frontend và UI/UX.
Hai agent phải dùng chung API contract đã thống nhất trước khi tích hợp hoặc đổi contract.

### VIII. Giới hạn ngữ cảnh

Chỉ đọc phần tài liệu và mã nguồn liên quan trực tiếp đến feature hoặc task hiện tại.
Mở rộng phạm vi đọc khi có dependency trực tiếp.

### IX. Kiến trúc phù hợp với đề tài

Ưu tiên tái sử dụng thành phần đã đáp ứng đặc tả và chọn giải pháp đơn giản, khả thi
với nguồn lực nghiên cứu sinh viên. Mọi phần phức tạp thêm phải có lý do trong plan.

### X. Phân loại bằng chứng

Ghi rõ mock, đầu ra của AI thật, kết quả thực nghiệm và đánh giá lâm sàng trong demo
và báo cáo. KPI trong `PROJECT.md` là mục tiêu nghiên cứu. Mọi kết quả công bố phải có
bằng chứng tương ứng với loại đánh giá.

## Ràng buộc nghiệm thu

Đối chiếu tiêu chí nghiệm thu với `PROJECT.md` và đặc tả được duyệt. Ghi lệnh kiểm thử,
kết quả và bằng chứng đo KPI áp dụng cho feature. Quy tắc y tế, nhãn hồ sơ và nhận định
chuyên môn phải được chuyên gia duyệt theo `AGENTS.md`.

## Quy trình phối hợp

Thực hiện Specify → Clarify khi cần → Plan → Tasks → Analyze trước khi triển khai.
Kiểm tra constitution trong plan và đối chiếu spec, code, API contract và bằng chứng kiểm thử
khi review. Khi phát hiện mâu thuẫn, dừng phần bị ảnh hưởng và báo người dùng.

## Governance

Mọi sửa đổi phải ghi lý do, tác động và cách xử lý các đặc tả hoặc contract bị ảnh hưởng.
Người dùng phê duyệt trước khi áp dụng. Áp dụng SemVer. Tăng MAJOR khi thay đổi quy tắc
theo cách không tương thích, MINOR khi thêm hoặc mở rộng quy tắc, PATCH khi làm rõ câu chữ
mà giữ nguyên nghĩa. Reviewer kiểm tra tuân thủ tại bước duyệt plan và trước khi merge.

**Version**: 1.0.0 | **Ratified**: 2026-12-02 | **Last Amended**: 2026-12-02
