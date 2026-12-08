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

**Quyết định thiết kế để review** — Dùng room được tạo sẵn trong cùng Zoom account, alias biết trước ở server và meeting participant link dự phòng. Chủ trì OAuth để nhận ZAK, backend ký SDK JWT cho role được suy ra và kiểm quyền trên mỗi lượt. Người dùng đã xác nhận host/participant live.

**Lý do** — A vẫn cho chủ trì mở hội chẩn trong Telemedicine, ít credential/phạm vi quản trị và không sinh external create side effects trong giao dịch. A vẫn cần xác minh host binding và luồng join. JWT SDK là credential nhúng, OAuth REST cấp quyền thực hiện thao tác quản lý.

**Đã cân nhắc** — REST tăng tiện dụng khi tạo meeting, nhưng cần quyền OAuth, xác định Zoom host, xử lý rate limit, timeout và orphan. Chưa chấp thuận phát sinh chi phí/quyền mới. [Kết quả và giới hạn Spike](technical-spike.md)

## R5 — CI và mức độ chứng minh

**Quyết định** — CI dùng adapter giả lập và dữ liệu tổng hợp. Real-stack E2E dùng backend, web và PostgreSQL thật với Zoom giả lập. Tách kết quả khỏi Spike live, manual Zoom acceptance và đánh giá MT3.

**Lý do** — Build lặp lại và không phụ thuộc tài khoản cá nhân. Test phần mềm kiểm được quyền, state isolation và lỗi. Chỉ môi trường Zoom thật chứng minh cuộc gọi và giới hạn nhà cung cấp.

**Đã cân nhắc** — Meeting thật trong required CI làm job phụ thuộc credential và mạng bên ngoài; chỉ dùng trong Spike/acceptance có kiểm soát.

## R6 — React candidate và Zoom Component View

**Khuyến nghị** — React/React DOM 18.3.1, types 18.3.32/18.3.7, Zoom Meeting SDK 6.10.5 pin, một React runtime với ZoomMtgEmbedded lazy-loaded. Candidate qua strict install, build, smoke và các suite đã ghi, người dùng đã join live. Panel overflow cần Frontend khắc phục theo Plan.

**Phương án đã xem xét** — Iframe hai runtime đã qua smoke trước đây, thêm ranh giới bundle/origin và postMessage. Live bằng ứng viên React 18 nhúng trực tiếp giúp giảm hai lớp tích hợp. Người dùng đã phê duyệt patch dependency riêng. Full regression PostgreSQL 17.9 là gate áp dụng. Required CI vẫn chạy ở mốc nghiệm thu.

## R7 — Nhận diện host và thời hạn cấp quyền

**Quyết định thiết kế để review** — Production Authorization Code confidential qua HTTPS, state một lần cùng cookie/session Telemedicine. Kiểm Zoom user/account từ GET /users/me theo mapping đã xác minh, rồi lấy ZAK từ GET /users/me/zak. Zoom Developer Docs xác nhận user:read:user cho Get a user và user:read:zak cho Get the user’s ZAK. App dev phải cấp scope và kiểm danh tính thật trước nghiệm thu confidential HTTPS. Chỉ đánh dấu live khi thành công với đúng Zoom host/account và bị từ chối với identity không khớp. Giữ ZAK ngắn hạn trong RAM, không lưu OAuth refresh/access token sau use case. SDK JWT và ZAK chỉ cấp cho browser đủ quyền, thất bại nếu scope, quyền hoặc credential đã đổi. Một backend worker cho prototype, restart yêu cầu consent lại.

**Lý do** — Scratch loopback PKCE chứng minh user consent và cuộc họp nhưng role đặt theo tiến trình. Production cần ràng buộc actor, ca, room và provider account; không dựa vào role từ client, quyền local hoặc payload ZAK chưa xác minh. Callback redacts toàn bộ query, kiểm replay và chỉ quay về route nội bộ. [Zoom OAuth](https://developers.zoom.us/docs/integrations/oauth/) · [Zoom granular scopes](https://developers.zoom.us/docs/integrations/oauth-scopes-granular/) · [SDK authorization](https://developers.zoom.us/docs/meeting-sdk/auth/)
