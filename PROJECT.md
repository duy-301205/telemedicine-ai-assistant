# Telemedicine AI Prototype

Sinh viên: Hoàng Mạnh Duy – K68A3.

## Đề tài và phạm vi
Xây dựng trợ lý AI phân tích hồ sơ và ảnh X-quang hỗ trợ chuẩn bị hội chẩn trực tuyến trong hệ thống Telemedicine. Chỉ tập trung X-quang ngực thẳng và ba nhãn Cardiomegaly (tim to), Pleural Effusion (tràn dịch màng phổi), Lung Opacity (đám mờ phổi). AI tạo báo cáo sơ bộ và checklist cho bác sĩ kiểm tra, không chẩn đoán xác định hay chỉ định điều trị.

## Mục tiêu và KPI bắt buộc
- **MT1:** Tiếp nhận hồ sơ, trích xuất triệu chứng, tiền sử, thuốc, dị ứng, thời điểm xét nghiệm. F1 trích xuất trường ≥0,90 trên ≥100 hồ sơ kiểm thử; 100% thông tin hiển thị có vị trí nguồn hoặc trạng thái “Chưa có dữ liệu”.
- **MT2:** Phân tích X-quang đa nhãn, kết hợp bằng chứng hồ sơ để tạo báo cáo sơ bộ và checklist. Macro-AUROC ≥0,85 cho ba nhãn; mục tiêu sensitivity ≥0,85 tại specificity ≥0,75, ngưỡng chốt trên validation; ≥90% nhận định trong báo cáo được chuyên gia đánh giá có căn cứ.
- **MT3:** Bác sĩ duyệt/chỉnh sửa báo cáo, mở phiên Zoom, lưu kết quả vào hồ sơ Telemedicine. ≥95% của 30 kịch bản hoàn thành đúng (ít nhất 29/30); báo cáo sẵn sàng p95 ≤60 giây kể từ khi hoàn tất tải hồ sơ tối đa hai trang và một ảnh; lưu đủ phiên bản AI và bản bác sĩ xác nhận.
- Các KPI là mục tiêu nghiên cứu, chưa phải kết quả thực nghiệm.

## Công nghệ và luồng nghiệp vụ
- React + TypeScript, React Router 7.18.7, Node.js 22.17.1 và npm 10.9.2. FastAPI, Python 3.12 qua uv và PostgreSQL 17.9. Lưu PDF/JSON. Tái sử dụng kho ảnh của Quang sau khi xác minh hợp đồng tích hợp.
- AI hồ sơ: đọc trực tiếp văn bản PDF khi có thể, OCR khi cần → JSON có validation → truy vết nguồn → hiển thị. Không suy diễn thông tin thiếu.
- AI ảnh: tiền xử lý → DenseNet/EfficientNet đa nhãn (3 logits, sigmoid, BCEWithLogitsLoss khi huấn luyện) → điểm dự đoán/ngưỡng → vùng quan tâm (Grad-CAM hoặc phương pháp phù hợp). Vùng quan tâm không xác định tổn thương.
- Tổng hợp bằng chứng và quy tắc/tài liệu được bác sĩ duyệt → báo cáo sơ bộ/checklist → bác sĩ chỉnh sửa, xác nhận → hội chẩn trong website bằng Zoom Meeting SDK for Web (Component View) → lưu hai phiên bản và kết quả hội chẩn. Zoom Meeting Link là phương án dự phòng. Ánh xạ FHIR R4 DiagnosticReport vẫn là mở rộng tùy chọn ngoài MVP.

## Dữ liệu và đánh giá
- VinDr-CXR: 18.000 ảnh với nhãn chuyên gia. Có thể chọn 3.000–5.000 ảnh giai đoạn đầu, đủ mẫu dương tính từng nhãn. Quyền truy cập yêu cầu xác thực, đào tạo và thỏa thuận sử dụng dữ liệu. Tuân thủ điều kiện cấp phép; không đưa dữ liệu hạn chế lên Git hoặc dịch vụ ngoài trái phép.
- Tách train/validation/test, tránh leakage, xử lý mất cân bằng, khóa ngưỡng trên validation trước khi test; giữ manifest, cấu hình, model version và kết quả. Xác nhận protocol chia tập và đo từng nhãn trước thực nghiệm.
- Khoảng 100 hồ sơ mô phỏng do chuyên gia biên soạn để kiểm thử; không ghép với ảnh rời rồi coi là đánh giá đa phương thức bệnh nhân thật. Chưa giả định đã có hồ sơ, nhãn chuẩn hoặc chuyên gia duyệt.
- MT1: precision/recall/F1, chất lượng citation. MT2: AUROC từng nhãn, macro, sensitivity, specificity, F1, confusion matrix, chuyên gia đánh giá nhận định. MT3: API/UI/E2E, 30 kịch bản, p95, lưu phiên bản. Ghi môi trường, dữ liệu, cách tính và bằng chứng; không tạo số liệu giả.

## Lộ trình triển khai

Hiện chưa có dữ liệu VinDr-CXR và bộ hồ sơ bệnh án mô phỏng phục vụ nghiên cứu.

### Giai đoạn 1 — Nền tảng, xác thực và luồng Web

| Feature | Phạm vi và phụ thuộc |
| --- | --- |
| **001 Foundation — DONE** | Đã nghiệm thu 17/17 task, review độc lập GO và merge vào main. [Bàn giao Foundation](specs/001-foundation/tasks.md#phase-6--hoàn-tất-nghiệm-thu) |
| **002 Authentication & User Management — Đã nghiệm thu và merge PR #16** | Hoàn tất 49/49 task trong phạm vi prototype nghiên cứu. SC-007 được chấp thuận với số đo tự động, phép đo thủ công chưa thực hiện. Cleanup timer chờ kích hoạt khi triển khai. [Hồ sơ nghiệm thu](specs/002-authentication-user-management/tasks.md#đối-chiếu-nghiệm-thu-t047--2026-12-05). |
| **003 Medical Record Management — Web + Mock AI** | **COMPLETE.** T028 được người dùng nghiệm thu trên 986d5fa. Required CI 47543077286 thành công. PR #20 và #21 đã merge. KPI MT1 chưa được đo. [Tasks](specs/003-medical-record/tasks.md) |
| **004 X-ray Analysis — Web + Mock AI** | **COMPLETE.** T023 được nghiệm thu Web + Mock trên 617ad4d dựa trên automated CI 47635051885 và Independent Review. T024 hoàn tất. PR #22 đã merge tại dcfcf07, cùng tree với revision đã kiểm thử. KPI MT2 chưa được đo. [Spec](specs/004-xray-management/spec.md) · [Plan](specs/004-xray-management/plan.md) · [Tasks](specs/004-xray-management/tasks.md) |
| **005 Report Generation — COMPLETE** | Tổng hợp và xuất báo cáo sơ bộ, checklist có bằng chứng. PR #23 đã merge tại 9a22f94d, cùng tree với T022 Final Required CI PASS (72251c6, run 47777710816). T023 được người dùng nghiệm thu Web + Mock theo G1–G6, Required CI và Independent Review trên 72251c6. T024 đã đóng. Kiểm thử thủ công và KPI nghiên cứu chưa được xác nhận. [Tasks và bằng chứng](specs/005-report-generation/tasks.md) |
| **006 Telemedicine Consultation** | Bác sĩ review, chỉnh sửa, xác nhận và lưu riêng bản AI và bản bác sĩ xác nhận. Hội chẩn qua Zoom nhúng trong workspace, xem hồ sơ, ảnh X-quang và báo cáo trong phiên, rồi lưu kết quả. Zoom Meeting Link là phương án dự phòng. |

**Phạm vi 002** — Ba vai trò ban đầu ADMIN, DOCTOR, STAFF. Đăng nhập, đăng xuất, làm mới phiên, xem tài khoản hiện tại, đổi mật khẩu. Admin quản lý tài khoản, gán vai trò, khóa và mở khóa. Có RBAC phía Backend, protected routes phía Frontend, audit logging cho thao tác quan trọng và bootstrap Admin an toàn. Đăng ký công khai và cổng thông tin bệnh nhân nằm ngoài MVP.

**Định hướng 002** — FastAPI, PostgreSQL, SQLAlchemy và Alembic. JWT access tối đa 15 phút, opaque refresh sinh ngẫu nhiên an toàn trong cookie HttpOnly, PostgreSQL chỉ lưu hash của refresh token, hỗ trợ xoay vòng, thu hồi và phát hiện dùng lại, Argon2id, giới hạn tốc độ đăng nhập, bảo vệ CSRF và cookie theo môi trường. Secret và mật khẩu lấy qua cấu hình an toàn. Quyền theo vai trò và quyền đối với từng ca được kiểm tra riêng. ADMIN không mặc nhiên có quyền đọc bệnh án.

Nguồn đăng nhập lấy từ IP peer hoặc một IP do proxy trong allowlist theo môi trường ghi đè. Tối đa 60 yêu cầu đăng nhập được nhận theo nguồn trong cửa sổ trượt 15 phút. Lượt thứ 60 tiếp tục theo chính sách cặp email–nguồn và kích hoạt chặn nguồn trong 15 phút. CLI vận hành chạy hằng ngày để dọn audit đủ 90 ngày, phiên và hash refresh đã đến hạn tuyệt đối, cùng trạng thái giới hạn đã hết hạn. Chi tiết tại [kế hoạch 002](specs/002-authentication-user-management/plan.md).

Giai đoạn Web dùng dữ liệu tổng hợp và Mock AI Provider, giữ interface và data contract để tích hợp AI thật. Ghi rõ nguồn Mock AI trong UI và bằng chứng kiểm thử. Kết quả mock chỉ dùng nghiệm thu luồng Web.

### Quyết định phạm vi Feature 006 — Zoom nhúng

T019 và T020 đã hoàn tất trên Draft PR #26. Reviewer độc lập chốt GO, đóng F006-001 và F006-002. Final Required CI đạt 840 pytest, 117 Vitest và 14 Playwright với Zoom Mock. Người dùng chấp nhận chuyển sang kiểm thử tổng hợp Feature 001–006 tại `http://localhost:5173` và hoãn phần kiểm chứng Live Zoom còn thiếu của T021–T022. Kết quả đã quan sát, giới hạn của lượt live và trạng thái nghiệm thu nằm trong [tasks.md](specs/006-telemedicine-consultation/tasks.md).

Backend Completion Gate T012 đã đạt trên hosted Linux x64. Antigravity có thể bắt đầu T013–T016 trên Draft PR #25. Xem revision, bằng chứng CI và các checkpoint còn lại trong [tasks.md](specs/006-telemedicine-consultation/tasks.md) và hướng dẫn tích hợp trong [quickstart.md](specs/006-telemedicine-consultation/quickstart.md).

Người dùng phê duyệt ngày 2026-12-06. Luồng chính dùng Zoom Meeting SDK for Web — Component View để nhúng cuộc họp trực tiếp vào website Telemedicine. Workspace hỗ trợ camera, microphone và chia sẻ màn hình, đồng thời cho người có quyền xem hồ sơ bệnh án, ảnh X-quang và báo cáo. Zoom Meeting Link dùng làm phương án dự phòng.

Định hướng kỹ thuật gồm React + TypeScript, `@zoom/meetingsdk` và `ZoomMtgEmbedded`. FastAPI xác minh quyền trước khi cấp Meeting SDK JWT. Dùng Zoom OAuth, REST API và ZAK theo nhu cầu đã xác minh. PostgreSQL lưu metadata cuộc họp và môi trường triển khai dùng HTTPS. Zoom Client Secret chỉ ở backend. Không ghi hình, tự động gửi dữ liệu bệnh án sang Zoom hoặc xây dựng WebRTC riêng.

Khi bắt đầu Feature 006, thực hiện Technical Spike trước khi chốt thiết kế hoặc triển khai:

- Xác minh thông tin xác thực Zoom App Marketplace, phiên bản SDK, tương thích React và khả năng nhúng Component View.
- Thử quyền tham gia và bắt đầu cuộc họp, yêu cầu host/ZAK, giới hạn tài khoản và giấy phép, cùng điều kiện Zoom xét duyệt ứng dụng tham gia cuộc họp bên ngoài tài khoản.
- Kiểm tra camera, microphone, chia sẻ màn hình, vòng đời SDK và cleanup, tương thích desktop/mobile và fallback bằng Meeting Link. Zoom mô tả Component View dành cho desktop, vì vậy cần ghi rõ kết quả kiểm chứng và cách dùng fallback trên mobile.
- Đối chiếu Zoom Developer Docs hiện hành và lưu bằng chứng spike trước khi chốt triển khai. [Web SDK](https://developers.zoom.us/docs/meeting-sdk/web/) · [Component View](https://developers.zoom.us/docs/meeting-sdk/web/component-view/) · [Get started](https://developers.zoom.us/docs/meeting-sdk/web/get-started/) · [Authorization](https://developers.zoom.us/docs/meeting-sdk/auth/) · [Credentials](https://developers.zoom.us/docs/meeting-sdk/get-credentials/)

Technical Spike meeting nội bộ đã đóng theo bằng chứng live S1–S4 do người dùng xác nhận. React/React DOM 18.3.1 và Zoom Meeting SDK 6.10.5 đã được phê duyệt. Confidential OAuth production và Zoom identity binding có checkpoint riêng. [Hồ sơ Feature 006](specs/006-telemedicine-consultation/technical-spike.md)

### Giai đoạn 2 — AI thật và nghiệm thu KPI

| Feature | Phạm vi và phụ thuộc |
| --- | --- |
| **007 Real Medical Record AI** | Tích hợp AI hồ sơ phục vụ MT1 khi có dữ liệu hợp lệ, qua interface chuẩn bị từ 003. |
| **008 Real X-ray AI** | Tích hợp AI X-quang phục vụ MT2 khi có dữ liệu hợp lệ, qua interface chuẩn bị từ 004. |
| **009 AI Integration & Evaluation** | Tích hợp bằng chứng thật vào luồng 005–006, nghiệm thu MT1–MT3 theo điều kiện đo đã giao và chuẩn bị demo nghiên cứu khi được duyệt. |

## Giới hạn và quyết định chưa chốt
Không thêm quản lý bệnh viện, đặt lịch khám, thanh toán, chatbot bệnh nhân, CT/MRI, nhãn ngoài phạm vi, video call riêng, tự kê đơn hoặc chẩn đoán. FHIR cần phê duyệt riêng. Zoom Meeting SDK thuộc phạm vi Feature 006 đã được phê duyệt. Kiến trúc chi tiết, API kho ảnh, cơ chế xác thực/kết nối Telemedicine, mẫu báo cáo, quy tắc chuyên môn, quyền dataset, phần cứng và môi trường đo KPI cần xác minh/chốt theo feature. Bảo vệ dữ liệu, không gửi hồ sơ thật ra ngoài khi chưa được phép. Đây là prototype nghiên cứu, không phải sản phẩm đã được đánh giá đủ điều kiện lâm sàng.

Hiện trạng: đã từng có prototype được báo cáo, nhưng chưa xác minh có nằm trong repository hiện tại hay không. Audit trước khi tạo hoặc viết lại code. Không đánh dấu PASS thiếu bằng chứng.
