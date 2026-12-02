# Feature Specification — 001 Project Foundation

**Feature Branch** — `001-foundation`
**Created** — 2026-12-02
**Status** — Approved
**Ngày phê duyệt** — 2026-12-02
**Input** — Nền tảng phát triển và kiểm thử tối thiểu cho MT1–MT3.

## Rà soát và phê duyệt

- Analyze lần 2 kết luận GO kỹ thuật ở mức đặc tả. D1, C1, A1, S1 và S2 đã được xử lý. Coverage FR/SC đạt 10/10 ở mức tài liệu. T002 chốt ví dụ 200/503, T014 thu bằng chứng CI khi đủ điều kiện.
- Ngày 2026-12-02, người dùng phê duyệt Spec, Plan và Tasks của Feature 001. T001 là task đầu tiên đủ điều kiện kỹ thuật và chờ được giao triển khai.

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Chạy và kiểm tra kết nối (Priority P1)

Người phát triển có thể chạy dự án từ bản checkout sạch theo hướng dẫn chung
và xác nhận giao diện gọi được dịch vụ, dịch vụ truy vấn được cơ sở dữ liệu.

**Giá trị** — Có môi trường tái lập để bắt đầu các feature sau.

**Kiểm thử độc lập** — Khởi động theo hướng dẫn và chạy kiểm tra từ giao diện.

1. Với cấu hình hợp lệ, kiểm tra trả về trạng thái sẵn sàng sau khi truy vấn thật thành công.
2. Khi ngắt cơ sở dữ liệu, kiểm tra báo chưa sẵn sàng. Khi kết nối lại, lần kiểm tra kế tiếp xác nhận đã phục hồi.
3. Khi thiếu hoặc sai cấu hình bắt buộc, thành phần liên quan báo lỗi phù hợp và không hiện giá trị bí mật.

### User Story 2 — Kiểm tra thay đổi tự động (Priority P2)

Người phát triển và reviewer chạy được các kiểm tra nền tảng trên máy phát triển và xem
kết quả CI của thay đổi dự kiến tích hợp.

**Giá trị** — Phát hiện lỗi giao diện, dịch vụ hoặc kết nối trước khi tích hợp thay đổi.

**Kiểm thử độc lập** — Chạy bộ kiểm tra với cấu hình kiểm thử và quan sát hai lượt CI.

1. Với cấu hình hợp lệ, bộ kiểm tra chạy và báo kết quả cho cả hai phần ứng dụng và kết nối dữ liệu.
2. Khi một kiểm tra bắt buộc thất bại, CI báo lượt chạy thất bại và cho biết kiểm tra nào lỗi.

### User Story 3 — Xác định nơi mở rộng (Priority P3)

Codex và Antigravity có thể xác định phần phụ trách và hợp đồng giao tiếp dùng chung
khi chuẩn bị các feature tiếp theo.

**Giá trị** — Thống nhất điểm tích hợp trước khi phát triển song song.

**Kiểm thử độc lập** — Rà soát cấu trúc và tài liệu nền tảng.

1. Reviewer xác định được nơi đặt giao diện, xử lý dịch vụ và truy cập dữ liệu, cùng nơi tra cứu hợp đồng cho luồng kiểm tra.

### Edge Cases

- Dịch vụ không truy cập được thì giao diện báo không kiểm tra được, không hiển thị trạng thái sẵn sàng.
- Cơ sở dữ liệu truy cập được nhưng truy vấn thất bại thì luồng báo chưa sẵn sàng.
- Cấu hình mẫu chỉ chứa giá trị minh họa. Lỗi trên giao diện, log và kết quả CI không tiết lộ bí mật kết nối.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** — Cung cấp hướng dẫn từ bản checkout sạch và cấu hình mẫu cho môi trường phát triển và kiểm thử.
- **FR-002** — Đọc cấu hình từ môi trường và báo rõ thiếu hoặc sai cấu hình bắt buộc mà không tiết lộ bí mật.
- **FR-003** — Có một luồng kiểm tra từ giao diện qua dịch vụ đến truy vấn thật trên cơ sở dữ liệu,
  phân biệt sẵn sàng, lỗi truy vấn/kết nối dữ liệu và trường hợp giao diện không gọi được dịch vụ.
- **FR-004** — Có kiểm thử tự động cho giao diện, dịch vụ, kết nối dữ liệu và đường lỗi liên quan,
  chạy được bằng lệnh có tài liệu. CI chạy các kiểm tra bắt buộc đối với thay đổi dự kiến tích hợp
  và báo thất bại khi có kiểm tra lỗi.
- **FR-005** — Phân định module giao diện, dịch vụ và truy cập dữ liệu. Tài liệu chỉ rõ nơi mở rộng
  cho các feature tiếp theo và vị trí hợp đồng giao tiếp dùng chung cho luồng kiểm tra.
- **FR-006** — Rà soát thành phần sẵn có trước khi tạo mới. Tái sử dụng phần đáp ứng đặc tả khi
  prototype được cung cấp hợp lệ, và ghi quyết định nếu cần thay thế.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — Từ một checkout sạch trên môi trường phát triển được hỗ trợ, một người phát triển
  làm theo tài liệu và hoàn tất một lượt kiểm tra thành công qua cả ba lớp.
- **SC-002** — Đạt 5/5 tình huống kiểm tra lỗi gồm thiếu hoặc sai cấu hình bắt buộc, dịch vụ không
  truy cập được, mất kết nối dữ liệu, truy vấn lỗi và phục hồi kết nối. Có 0 bí mật bị lộ
  qua giao diện, log hoặc đầu ra CI trong các tình huống kiểm tra.
- **SC-003** — Có hai lượt CI làm bằng chứng, một lượt hợp lệ thành công và một lượt có lỗi kiểm thử
  được báo thất bại. Kết quả chỉ rõ các kiểm tra bắt buộc đã chạy hoặc lý do bị chặn.
- **SC-004** — Reviewer xác định được 3/3 ranh giới module và 1/1 nơi tra cứu hợp đồng giao tiếp
  ngay từ tài liệu repository. Có một ghi nhận rà soát quyết định tái sử dụng hoặc tạo mới.

## Assumptions

- Stack là ràng buộc đã chốt trong PROJECT.md. Giao diện dùng React + TypeScript,
  dịch vụ dùng FastAPI + Python và cơ sở dữ liệu dùng PostgreSQL.
- Tại thời điểm Specify, checkout chỉ có tài liệu nền tảng và Spec Kit. Chưa thấy mã ứng dụng,
  cấu hình CI hoặc prototype có thể tái sử dụng trong repository hiện tại.
- Nghiệm thu dùng môi trường phát triển và CI với dữ liệu kiểm thử phi y tế. Feature chỉ
  chứng minh nền tảng, không triển khai trích xuất, phân tích ảnh, sinh báo cáo, duyệt hồ sơ,
  Zoom hoặc lưu kết quả hội chẩn. Các KPI MT1–MT3 được giữ theo PROJECT.md và đo ở feature tương ứng.
- Repository hiện chưa có prototype. Chỉ tái sử dụng prototype bên ngoài khi được cung cấp
  và có quyền sử dụng hợp lệ. Plan và research chọn Windows 10 x64, PowerShell, Docker Compose
  cho phát triển và GitHub Actions cho CI.
