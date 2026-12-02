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

## Lộ trình feature dự kiến
1. `001-foundation`: rà soát repository, tái sử dụng prototype nếu có; chuẩn hóa môi trường, cấu trúc, kiểm thử và CI cơ bản nếu còn thiếu.
2. `002-medical-record-extraction`: MT1, tiếp nhận hồ sơ, PDF/OCR, JSON, nguồn, UI và đánh giá.
3. `003-xray-analysis`: MT2, chuẩn bị dữ liệu, huấn luyện/đánh giá, inference, vùng quan tâm, UI.
4. `004-report-generation`: MT2, tổng hợp báo cáo/checklist và đánh giá chuyên gia.
5. `005-telemedicine-consultation`: MT3, duyệt, Zoom, lưu phiên bản và nghiệm thu; chuẩn bị phát hành demo nghiên cứu nếu được duyệt.

## Giới hạn và quyết định chưa chốt
Không thêm quản lý bệnh viện, đặt lịch khám, thanh toán, chatbot bệnh nhân, CT/MRI, nhãn ngoài phạm vi, video call riêng, tự kê đơn hoặc chẩn đoán. Không tự triển khai Meeting SDK/FHIR. Kiến trúc chi tiết, API kho ảnh, cơ chế xác thực/kết nối Telemedicine, mẫu báo cáo, quy tắc chuyên môn, quyền dataset, phần cứng và môi trường đo KPI cần xác minh/chốt theo feature. Bảo vệ dữ liệu, không gửi hồ sơ thật ra ngoài khi chưa được phép. Đây là prototype nghiên cứu, không phải sản phẩm đã được đánh giá đủ điều kiện lâm sàng.

Hiện trạng: đã từng có prototype được báo cáo, nhưng chưa xác minh có nằm trong repository hiện tại hay không. Audit trước khi tạo hoặc viết lại code. Không đánh dấu PASS thiếu bằng chứng.
