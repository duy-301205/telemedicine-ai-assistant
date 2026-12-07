# Research: Telemedicine Consultation

## R1 — Duyệt báo cáo cạnh phiên bản AI

**Quyết định** — Tạo dữ liệu nháp và xác nhận độc lập với các bảng 005, tham chiếu cùng ca và đúng version. Tái sử dụng provenance/fingerprint của 005. Dùng head xác nhận theo ca để kiểm xung đột giữa nhiều bác sĩ.

**Lý do** — 005 lưu phiên bản bất biến và đối chiếu source readiness. Tách đầu ra bác sĩ bảo toàn evidence, có thể giữ lịch sử và tái kiểm điều kiện dùng lại sau đổi nguồn.

**Đã cân nhắc** — Ghi đè bản 005 vi phạm yêu cầu bất biến. Chọn bản có timestamp lớn nhất gây mơ hồ khi thay nguồn hoặc cạnh tranh xác nhận. Dùng một head rõ ràng để khóa kỳ vọng.

## R2 — Transaction phía ứng dụng và ràng buộc DB

**Quyết định** — Dùng thứ tự khóa identity/session → ca hiện hành, preconditions để phát hiện stale write, DB unique có điều kiện cho một phiên chưa kết thúc. Ghi trạng thái, projection lịch sử và audit thành công cùng transaction. Dùng operation identity khi retry.

**Lý do** — Bắt race với thu hồi quyền, thay nguồn, ghi nhiều tab và mất phản hồi trong cùng nguồn sự thật PostgreSQL.

**Đã cân nhắc** — Chỉ kiểm uniqueness ở frontend hoặc chỉ khóa draft không bắt được xung đột chéo bác sĩ và ca. Distributed lock và hàng đợi thêm hạ tầng khi chưa có nhu cầu.

## R3 — Bằng chứng và xuất báo cáo

**Quyết định** — Giữ snapshot 005, dẫn chứng nguyên bản theo đúng nhận định và hiển thị nội dung sửa như doctor-authored. Dựng một projection cho PDF/JSON rồi kiểm quyền lại trước phát. Ghi cảnh báo nguồn lịch sử trên bản xuất theo trạng thái quan sát.

**Lý do** — Cùng projection giảm lệch format. Kế thừa font Unicode và cách xuất an toàn của 005 khi phù hợp.

**Đã cân nhắc** — Sao chép tệp y tế làm tăng đồ thị dữ liệu, retention và bảo mật. Đánh dấu mọi nhận định chỉnh sửa là AI sai provenance.

## R4 — Meeting provisioning và auth

**Khuyến nghị tạm thời** — Spike với meeting được host thử tạo sẵn trong account có quyền. Telemedicine kiểm quyền join, tạo JWT ở server và giữ phần identity/host-specific theo yêu cầu đã xác minh. Fallback qua link dành cho đúng quyền. Đánh giá REST/OAuth nếu A không đáp ứng nghiệp vụ hoặc thao tác thủ công gây trở ngại có bằng chứng.

**Lý do** — A vẫn cho chủ trì mở hội chẩn trong Telemedicine, ít credential/phạm vi quản trị và không sinh external create side effects trong giao dịch. A vẫn cần xác minh host binding và luồng join. JWT SDK là credential nhúng, OAuth REST cấp quyền thực hiện thao tác quản lý.

**Đã cân nhắc** — REST tăng tiện dụng khi tạo meeting, nhưng cần quyền OAuth, xác định Zoom host, xử lý rate limit, timeout và orphan. Chưa chấp thuận phát sinh chi phí/quyền mới. [Kết quả và giới hạn Spike](technical-spike.md)

## R5 — CI và mức độ chứng minh

**Quyết định** — CI dùng adapter giả lập và dữ liệu tổng hợp. Real-stack E2E dùng backend, web và PostgreSQL thật với Zoom giả lập. Tách kết quả khỏi Spike live, manual Zoom acceptance và đánh giá MT3.

**Lý do** — Build lặp lại và không phụ thuộc tài khoản cá nhân. Test phần mềm kiểm được quyền, state isolation và lỗi. Chỉ môi trường Zoom thật chứng minh cuộc gọi và giới hạn nhà cung cấp.

**Đã cân nhắc** — Meeting thật trong required CI làm job phụ thuộc credential và mạng bên ngoài; chỉ dùng trong Spike/acceptance có kiểm soát.
