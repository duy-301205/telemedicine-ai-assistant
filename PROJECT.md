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
- React + TypeScript, FastAPI + Python, PostgreSQL; lưu PDF/JSON. Tái sử dụng kho ảnh của Quang sau khi xác minh hợp đồng tích hợp.
- AI hồ sơ: đọc trực tiếp văn bản PDF khi có thể, OCR khi cần → JSON có validation → truy vết nguồn → hiển thị. Không suy diễn thông tin thiếu.
- AI ảnh: tiền xử lý → DenseNet/EfficientNet đa nhãn (3 logits, sigmoid, BCEWithLogitsLoss khi huấn luyện) → điểm dự đoán/ngưỡng → vùng quan tâm (Grad-CAM hoặc phương pháp phù hợp). Vùng quan tâm không xác định tổn thương.
- Tổng hợp bằng chứng và quy tắc/tài liệu được bác sĩ duyệt → báo cáo sơ bộ/checklist → bác sĩ chỉnh sửa, xác nhận → mở Zoom bằng join link → lưu hai phiên bản. Meeting SDK và ánh xạ FHIR R4 DiagnosticReport là mở rộng tùy chọn, không thuộc MVP bắt buộc.

## Dữ liệu và đánh giá
- VinDr-CXR: 18.000 ảnh với nhãn chuyên gia. Có thể chọn 3.000–5.000 ảnh giai đoạn đầu, đủ mẫu dương tính từng nhãn. Quyền truy cập yêu cầu xác thực, đào tạo và thỏa thuận sử dụng dữ liệu. Tuân thủ điều kiện cấp phép; không đưa dữ liệu hạn chế lên Git hoặc dịch vụ ngoài trái phép.
- Tách train/validation/test, tránh leakage, xử lý mất cân bằng, khóa ngưỡng trên validation trước khi test; giữ manifest, cấu hình, model version và kết quả. Xác nhận protocol chia tập và đo từng nhãn trước thực nghiệm.
- Khoảng 100 hồ sơ mô phỏng do chuyên gia biên soạn để kiểm thử; không ghép với ảnh rời rồi coi là đánh giá đa phương thức bệnh nhân thật. Chưa giả định đã có hồ sơ, nhãn chuẩn hoặc chuyên gia duyệt.
- MT1: precision/recall/F1, chất lượng citation. MT2: AUROC từng nhãn, macro, sensitivity, specificity, F1, confusion matrix, chuyên gia đánh giá nhận định. MT3: API/UI/E2E, 30 kịch bản, p95, lưu phiên bản. Ghi môi trường, dữ liệu, cách tính và bằng chứng; không tạo số liệu giả.

## Lộ trình triển khai

Hiện chưa có dữ liệu VinDr-CXR và bộ hồ sơ bệnh án mô phỏng phục vụ nghiên cứu.

### Giai đoạn 1 — Hoàn thiện nền tảng và luồng Web

- **Foundation 001 đã hoàn thành** — 17/17 task đạt, review độc lập GO. Kết quả nghiệm thu được ghi tại [Tổng hợp bàn giao Foundation](specs/001-foundation/tasks.md#phase-6--hoàn-tất-nghiệm-thu).
- Hoàn thiện backend, frontend, database, API, giao diện và luồng nghiệp vụ từ tiếp nhận hồ sơ và ảnh đến hiển thị báo cáo sơ bộ và checklist, bác sĩ chỉnh sửa và xác nhận, mở Zoom bằng join link và lưu các phiên bản vào hồ sơ Telemedicine.
- Dùng Mock AI Provider và dữ liệu kiểm thử giả lập khi cần để phát triển và kiểm thử luồng Web. Thiết kế interface và data contract chung để tích hợp AI thật mà không phải viết lại luồng nghiệp vụ, API hoặc giao diện.
- Ghi rõ nguồn kết quả là mock hay AI thật trên giao diện và trong bằng chứng kiểm thử. Không dùng kết quả mock để đánh giá KPI AI.

### Giai đoạn 2 — Tích hợp AI thật và nghiệm thu KPI

- Sau khi có dữ liệu hợp lệ cho từng hạng mục, triển khai AI hồ sơ MT1 (`002-medical-record-extraction`) và AI X-quang MT2 (`003-xray-analysis`). Tích hợp qua interface và data contract đã chuẩn bị.
- Tổng hợp bằng chứng thật từ hồ sơ và ảnh để tạo báo cáo sơ bộ và checklist (`004-report-generation`). Tích hợp vào luồng bác sĩ xác nhận, Zoom và lưu kết quả (`005-telemedicine-consultation`), rồi nghiệm thu MT1–MT3 theo KPI và điều kiện đo đã giao. Chuẩn bị phát hành demo nghiên cứu khi được duyệt.

## Giới hạn và quyết định chưa chốt
Không thêm quản lý bệnh viện, đặt lịch khám, thanh toán, chatbot bệnh nhân, CT/MRI, nhãn ngoài phạm vi, video call riêng, tự kê đơn hoặc chẩn đoán. Không tự triển khai Meeting SDK/FHIR. Kiến trúc chi tiết, API kho ảnh, cơ chế xác thực/kết nối Telemedicine, mẫu báo cáo, quy tắc chuyên môn, quyền dataset, phần cứng và môi trường đo KPI cần xác minh/chốt theo feature. Bảo vệ dữ liệu, không gửi hồ sơ thật ra ngoài khi chưa được phép. Đây là prototype nghiên cứu, không phải sản phẩm đã được đánh giá đủ điều kiện lâm sàng.

Hiện trạng: đã từng có prototype được báo cáo, nhưng chưa xác minh có nằm trong repository hiện tại hay không. Audit trước khi tạo hoặc viết lại code. Không đánh dấu PASS thiếu bằng chứng.
