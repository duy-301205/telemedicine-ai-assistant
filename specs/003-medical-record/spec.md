# Feature Specification: 003 — Medical Record Management (Web + Mock AI)

**Feature Branch**: `codex/update` (Backend), sau đó `antigravity/update` (Frontend)

**Created**: 2026-12-03

**Status**: Chờ rà soát quyền truy cập sau Feature 002. Giữ phạm vi 3 User Stories, 11 FR và 7 SC đã duyệt; phần xác thực và phân quyền cần duyệt lại.

**Input**: Tiếp nhận và quản lý hồ sơ bệnh án PDF trên Web, dùng kết quả Mock AI có thể truy về nguồn để hỗ trợ bác sĩ chuẩn bị hội chẩn.

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Tạo và tra cứu ca bệnh (Priority: P1)

Bác sĩ tạo ca bệnh và mở lại ca từ danh sách để tiếp tục chuẩn bị hội chẩn.

**Lý do ưu tiên** — Ca bệnh là điểm bắt đầu của luồng tiếp nhận và là nơi gắn hồ sơ.

**Kiểm thử độc lập** — Tạo hai ca trong môi trường demo, tải lại danh sách và mở lần lượt từng ca.

**Acceptance Scenarios**

1. **Given** danh sách chưa có ca, **When** bác sĩ mở danh sách, **Then** hệ thống hiển thị trạng thái trống và thao tác tạo ca.
2. **Given** bác sĩ đã đăng nhập và có quyền tạo ca, **When** hai ca được tạo thành công, **Then** chúng có mã khác nhau, vẫn xuất hiện sau khi tải lại và mỗi mã mở đúng chi tiết ca.
3. **Given** một ca đã được tạo, **When** bác sĩ mở chi tiết trước khi tải hồ sơ, **Then** hệ thống hiển thị mã ca và trạng thái chưa có PDF.
4. **Given** tải danh sách hoặc chi tiết gặp lỗi tạm thời, **When** bác sĩ thử lại sau khi dịch vụ phục hồi, **Then** giao diện báo đang tải rồi hiển thị dữ liệu hiện tại. Mã ca không tồn tại cho trạng thái không tìm thấy.

### User Story 2 — Tiếp nhận và đọc PDF (Priority: P1)

Bác sĩ tải hồ sơ tổng hợp vào đúng ca và đọc PDF trực tiếp trên Web.

**Lý do ưu tiên** — Bác sĩ cần đọc tài liệu gốc để kiểm tra hồ sơ trước hội chẩn.

**Kiểm thử độc lập** — Dùng hai ca có sẵn và PDF tổng hợp, kiểm thử tải, mở lại, kiểm tra giới hạn và truy cập chéo ca.

**Acceptance Scenarios**

1. **Given** ca chưa có hồ sơ, **When** bác sĩ tải PDF hợp lệ có một hoặc hai trang trong giới hạn dung lượng, **Then** Web báo tiến độ và kết quả, lưu file cùng metadata vào đúng ca và hiển thị mọi trang ngay trong chi tiết. Mở lại ca vẫn đọc được PDF đã lưu.
2. **Given** file rỗng, sai định dạng, hỏng, cần mật khẩu, quá hai trang hoặc vượt giới hạn dung lượng, **When** người dùng gửi file, **Then** hệ thống từ chối, hiển thị lý do và cho chọn file khác. Chi tiết ca không hiển thị file lỗi như hồ sơ đã lưu.
3. **Given** lỗi tạm thời trong lúc tải hoặc hiển thị PDF, **When** bác sĩ thử lại sau khi hệ thống phục hồi, **Then** file được tải hoặc hiển thị thành công và ca chỉ có một hồ sơ.
4. **Given** một PDF đã được lưu, **When** có yêu cầu đọc bằng ngữ cảnh ca khác, tham chiếu đường dẫn tùy ý từ tài khoản chưa xác thực hoặc tài khoản không có quyền trên ca, **Then** hệ thống từ chối và không trả nội dung file hay đường dẫn lưu trữ. Nếu có yêu cầu tải PDF thứ hai vào chính ca đó, hồ sơ hiện tại được giữ nguyên và giao diện giải thích giới hạn.

### User Story 3 — Đọc kết quả Mock AI và đối chiếu nguồn (Priority: P2)

Bác sĩ xem năm nhóm thông tin trong hồ sơ và chọn trích dẫn để đối chiếu với PDF gốc.

**Lý do ưu tiên** — Luồng này kiểm thử việc truy vết thông tin để chuẩn bị tích hợp AI thật ở giai đoạn sau.

**Kiểm thử độc lập** — Dùng một ca chứa PDF khớp fixture, một ca chứa PDF hợp lệ ngoài fixture và mô phỏng một lỗi Mock AI tạm thời.

**Acceptance Scenarios**

1. **Given** PDF khớp fixture có kết quả JSON đã đối chiếu, **When** Mock AI hoàn tất, **Then** Web hiển thị nhãn Mock AI, đúng năm nhóm theo FR-007, mỗi mục có trích dẫn và nhóm thiếu dữ liệu ghi “Chưa có dữ liệu”.
2. **Given** một mục có trích dẫn, **When** bác sĩ chọn trích dẫn, **Then** trình xem mở đúng trang và đánh dấu vùng chứa nội dung tương ứng trên PDF của ca.
3. **Given** PDF hợp lệ ngoài fixture, kể cả file trùng tên với fixture, **When** Mock AI xử lý, **Then** Web báo “Không có dữ liệu Mock AI cho hồ sơ này”, hiển thị năm nhóm với trạng thái “Chưa có dữ liệu” và không có trích dẫn. Bác sĩ vẫn đọc được PDF.
4. **Given** Mock AI gặp lỗi tạm thời sau khi lưu PDF, **When** bác sĩ thử xử lý lại, **Then** Web chuyển từ lỗi sang đang xử lý rồi sang kết quả sau khi dịch vụ phục hồi. Bác sĩ vẫn xem được PDF và không phải tải lại file. Giao diện không hiển thị kết quả của lần xử lý lỗi hoặc ca khác như kết quả hiện tại.

### Edge Cases

- PDF hợp lệ đúng hai trang hoặc đúng giới hạn dung lượng được chấp nhận. PDF ba trang hoặc vượt giới hạn một byte bị từ chối.
- File đổi đuôi thành `.pdf`, PDF rỗng, file hỏng hoặc PDF yêu cầu mật khẩu đều bị từ chối. PDF chỉ chứa ảnh nhưng đọc được vẫn có thể hiển thị và tuân theo quy tắc khớp fixture.
- Hai ca tải PDF trùng tên vẫn mở đúng tài liệu của từng ca. PDF bị thay đổi nội dung so với fixture không nhận kết quả của fixture cũ.
- Tải thất bại giữa chừng hoặc hai lượt gửi cạnh tranh không làm lộ hồ sơ dở dang, ghi đè file đã tiếp nhận hoặc tạo hai PDF trên một ca.
- Kết quả có trích dẫn ngoài trang, ngoài vùng trang hoặc gắn nhầm tài liệu được xem là lỗi xử lý. Web vẫn cho đọc PDF và không công bố kết quả có trích dẫn lỗi.
- Trong khi chuyển ca hoặc thử lại, giao diện chỉ được hiển thị PDF và kết quả thuộc ca đang mở.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** — Hệ thống phải cho bác sĩ tạo ca với mã duy nhất, xem danh sách và mở chi tiết theo mã. Ca đã tạo phải tra cứu lại được sau khi tải lại trang.
- **FR-002** — Hệ thống phải tiếp nhận tối đa một PDF có thể mở được cho mỗi ca, từ một đến hai trang, tối đa 10 MiB (10.485.760 byte). Hệ thống xác minh nội dung file và nêu lý do khi từ chối file sai định dạng, rỗng, hỏng, cần mật khẩu hoặc vượt giới hạn.
- **FR-003** — Khi tiếp nhận thành công, hệ thống phải lưu file cùng mã hồ sơ, mã ca, tên file gốc, dung lượng, số trang và thời điểm tiếp nhận. Hồ sơ chỉ xuất hiện sau khi cả file và metadata đã lưu thành công. Gửi lại hoặc gửi đồng thời không được tạo thêm hồ sơ hay ghi đè hồ sơ đã lưu.
- **FR-004** — Backend phải xác thực người dùng qua Feature 002 và kiểm tra quyền theo thao tác và theo từng ca. Danh sách, chi tiết, upload, PDF và kết quả mock chỉ truy cập được theo chính sách quyền đã duyệt. PDF phải thuộc đúng ca được yêu cầu. ADMIN không mặc nhiên được đọc bệnh án. Tham chiếu sai ca, đường dẫn tùy ý và biến thể path traversal phải bị từ chối. Phản hồi cho người dùng không tiết lộ đường dẫn lưu trữ nội bộ.
- **FR-005** — Web phải hiển thị PDF đã lưu trực tiếp trong chi tiết ca và cho bác sĩ chuyển giữa các trang.
- **FR-006** — Mock AI Provider phải tách biệt với AI thật và chỉ trả kết quả từ cặp PDF tổng hợp và JSON đã đối chiếu khi nội dung tài liệu khớp fixture. Đầu vào xác định đúng PDF cần xử lý. Đầu ra có cấu trúc biểu diễn kết quả, trạng thái xử lý, nguồn tạo kết quả và vị trí nguồn để sau này có thể dùng chung với AI thật.
- **FR-007** — Web phải ghi nhãn “Mock AI” cho mọi kết quả mock và hiển thị đúng năm nhóm theo thứ tự **Triệu chứng, Tiền sử, Thuốc, Dị ứng, Thời điểm xét nghiệm**. Mỗi mục có dữ liệu phải có trang và vùng nguồn tương ứng. Nhóm thiếu dữ liệu phải ghi “Chưa có dữ liệu”. Không suy diễn hoặc điền giá trị mặc định thay cho nội dung hồ sơ.
- **FR-008** — Mỗi trích dẫn phải đưa trình xem tới đúng trang và đánh dấu vùng nguồn trong đúng PDF. Kết quả có liên kết nguồn sai tài liệu hoặc tọa độ không hợp lệ phải chuyển sang trạng thái lỗi thay vì được công bố.
- **FR-009** — Với PDF hợp lệ ngoài fixture, Web phải phân biệt trạng thái “Không có dữ liệu Mock AI cho hồ sơ này” với lỗi xử lý và kết quả fixture có nhóm thiếu. Các nhóm hiển thị “Chưa có dữ liệu”, không gắn vị trí nguồn và PDF vẫn đọc được.
- **FR-010** — Web phải thể hiện trạng thái đang tải hoặc xử lý, trống, thành công và lỗi tại các bước liên quan. Cho phép thử lại khi tải danh sách, chi tiết, tải lên, hiển thị PDF hoặc xử lý mock gặp lỗi có thể phục hồi. Lỗi kiểm tra file phải cho phép chọn file khác. Thử lại xử lý mock dùng PDF đã lưu.
- **FR-011** — Demo, fixture và bằng chứng kiểm thử chỉ dùng hồ sơ tổng hợp. Git không chứa secret hoặc hồ sơ bệnh nhân thật. Bằng chứng kiểm thử phải ghi rõ nguồn Mock AI và chỉ dùng để nghiệm thu hành vi Web/Mock.

### Key Entities

- **Ca bệnh** — Đơn vị chuẩn bị hội chẩn có mã duy nhất và có tối đa một hồ sơ PDF trong MVP.
- **Hồ sơ PDF** — Tài liệu gắn với một ca, gồm mã hồ sơ, file và metadata tiếp nhận.
- **Fixture Mock AI** — Cặp PDF tổng hợp và JSON kết quả đã đối chiếu với chính PDF đó.
- **Kết quả trích xuất** — Trạng thái xử lý và nguồn tạo kết quả cho một PDF, gồm năm nhóm với các mục có trích dẫn hoặc trạng thái thiếu dữ liệu.
- **Vị trí nguồn** — Tham chiếu tới PDF cụ thể, số trang tính từ 1 và vùng chứa nội dung gốc.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — Tạo hai ca trong demo, nhận hai mã khác nhau và mở lại đúng 2/2 ca từ danh sách sau khi tải lại. Kiểm tra thành công trạng thái danh sách trống, chi tiết chưa có PDF và mã ca không tồn tại. (FR-001, FR-010)
- **SC-002** — 100% PDF hợp lệ trong bộ kiểm thử biên được tiếp nhận, lưu đủ metadata và mở lại đúng ca, bao gồm PDF một trang, hai trang và đúng giới hạn dung lượng. 100% mẫu rỗng, sai định dạng, hỏng, cần mật khẩu, ba trang, vượt giới hạn và lượt gửi hồ sơ thứ hai bị từ chối. Lỗi giữa chừng và gửi đồng thời để lại tối đa một hồ sơ hoàn chỉnh cho mỗi ca. (FR-002, FR-003, FR-005)
- **SC-003** — 0 yêu cầu đọc thiếu xác thực, thiếu quyền theo vai trò hoặc theo ca, đọc với cặp ca–PDF sai hoặc path traversal trong bộ kiểm thử nhận được nội dung PDF hay đường dẫn lưu trữ nội bộ. (FR-004)
- **SC-004** — Bộ fixture có ít nhất một mục có nguồn cho mỗi nhóm và ít nhất một nhóm thiếu dữ liệu. Với mỗi kết quả fixture, Web hiển thị đúng 5/5 nhóm và nhãn Mock AI. 100% mục có dữ liệu trong fixture hiển thị đúng nội dung và khi bấm trích dẫn dẫn tới trang và vùng khớp nguồn đã đối chiếu. 100% nhóm thiếu hiển thị “Chưa có dữ liệu”. Mẫu có trích dẫn không hợp lệ chuyển sang lỗi. (FR-006, FR-007, FR-008)
- **SC-005** — 100% mẫu ngoài fixture trong bộ kiểm thử, gồm PDF trùng tên và PDF đã sửa nội dung, vẫn xem được PDF, có trạng thái thiếu dữ liệu mock rõ ràng và hiển thị 0 trích dẫn. (FR-006, FR-009)
- **SC-006** — Cả năm luồng có lỗi tạm thời được kiểm thử (danh sách, chi tiết, tải lên, xem PDF và xử lý mock) đều hiển thị lỗi, cho thử lại và trở về trạng thái đúng khi dịch vụ phục hồi. Thử lại xử lý mock không yêu cầu tải lại PDF. (FR-010)
- **SC-007** — 100% PDF dùng trong bộ fixture và demo nghiệm thu là dữ liệu tổng hợp. 0 secret hoặc hồ sơ thật trong thay đổi của feature. 100% bằng chứng dùng kết quả Mock AI có ghi nhãn nguồn. (FR-011)

Các SC trên dùng để nghiệm thu Web và luồng Mock AI theo fixture. F1 trích xuất và các KPI MT1–MT3 tiếp tục áp dụng theo `PROJECT.md` trong giai đoạn đánh giá nghiên cứu riêng.

## Assumptions

- Foundation 001 là baseline. Feature 002 Authentication & User Management phải hoàn thành trước triển khai 003. Demo nội bộ sử dụng tài khoản cá nhân và dữ liệu tổng hợp.
- Mỗi ca có một PDF, giới hạn đề xuất 10 MiB. Mã ca đủ để nhận diện ca tổng hợp trong MVP. Chỉnh sửa, xoá, thay PDF và quản lý nhiều tài liệu nằm ngoài phạm vi.
- Ngoài phạm vi gồm AI thật, OCR, LLM Extraction, huấn luyện model, X-quang, Grad-CAM, tổng hợp báo cáo, bác sĩ xác nhận báo cáo, Zoom, đánh giá KPI MT1–MT3 và nghiệp vụ bệnh viện.
- Feature này thuộc giai đoạn 1. AI hồ sơ thật thuộc Feature 007 khi có dữ liệu hợp lệ.
- Backend First áp dụng sau khi đặc tả được duyệt. Codex triển khai Backend trên `codex/update`. Sau khi review và người dùng duyệt merge Backend vào `main`, Antigravity đồng bộ rồi triển khai Frontend trên `antigravity/update` theo contract đã thống nhất.
- Khi quay lại 003, cần chốt ma trận vai trò theo thao tác, quy tắc cấp quyền từng ca và hành vi khi quyền bị thu hồi. Chi tiết triển khai và contract cần rà lại sau khi 002 được nghiệm thu.
