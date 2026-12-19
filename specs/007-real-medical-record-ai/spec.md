# 007 · Trích xuất hồ sơ có bằng chứng (MT1)

Duyệt có điều kiện cho Batch 1 · 12/12/2026 · codex/update · theo PROJECT.md và Constitution 1.0.0.

## User scenarios & testing

### US1 (P1) · Kiểm chứng độc lập
Người nghiên cứu cần kiểm tra một hồ sơ giả lập trước khi kết nối Web. Với PDF tiếng Việt hai trang, khi chạy độc lập, nhận năm nhóm, từng giá trị kèm nguyên văn và vị trí, trạng thái đối chiếu, phiên bản và thời gian. Với trang scan xen trang chữ, nhận lý do từ chối trước khi gửi ra ngoài. Kiểm độc lập bằng đối chiếu từng dòng với nhãn và PDF.

### US2 (P1) · Phân tích trong ca
Bác sĩ phụ trách hoặc thành viên hợp lệ cần dùng lại kết quả đúng hồ sơ. Khi hai yêu cầu trùng nhau chỉ một lần xử lý được nhận. Khi mất quyền giữa chừng không ghi hoặc trả dữ liệu mới. Khi đổi nguồn phân tích, kết quả cũ vẫn ghi đúng xuất xứ đến khi chạy lại thành công. Kiểm bằng hai phiên và báo cáo trước/sau.

### US3 (P2, bắt buộc MVP) · Kiểm tra trên Web
Bác sĩ chọn một thông tin ở trang hai, thấy đúng đoạn tô sáng và nhãn hỗ trợ. Khi đổi ca hoặc bị từ chối quyền, dữ liệu cũ biến mất. Kiểm riêng với phản hồi mẫu có phủ định, thiếu, lỗi và nguồn xoay.

## Requirements

- FR01 · US1. Một PDF ít nhất một trang ≤10 MiB. Giữ thứ tự, tiêu đề thật, dòng, đoạn và bảng đơn giản. Từ chối tài liệu hỏng, chữ lỗi hoặc bố cục không xác định được, phân biệt lỗi upload với chưa hỗ trợ.
- FR02 · US1. Đọc chung cả hồ sơ bằng AI thật. Trả đúng triệu chứng, tiền sử, thuốc đang dùng, dị ứng, thời điểm xét nghiệm. Mỗi nhóm có nhiều mục hoặc “Chưa có dữ liệu” khi không đề cập.
- FR03 · US1. Giữ phủ định rõ như “không dị ứng thuốc”, chủ thể, thời điểm và liều có nguồn. Loại thuốc ngừng/đề xuất khỏi thuốc đang dùng, tách tiền sử gia đình, không dùng ngày nhập viện thay xét nghiệm. Gắn nhãn chưa chắc/mâu thuẫn để bác sĩ kiểm tra, không suy diễn hay chẩn đoán.
- FR04 · US1. Mọi mục công bố có nguyên văn và vùng nguồn duy nhất xác định được, kể cả nhiều dòng hoặc khối liền nhau. Không xác minh được thì từ chối kết quả và nêu lỗi riêng.
- FR05 · US1. Chạy độc lập cùng quy trình với Web, ghi kết quả có thể tái lập và số liệu theo research.md.
- FR06 · US2. Giữ upload, quyền theo ca, kết quả giả lập và chế độ thiếu mẫu. Không chuyển ngầm sang giả lập. Mở lại không gọi AI. Cho phép chủ động chạy lại khi đổi cấu hình hoặc sau lỗi.
- FR07 · US2. Ngăn xử lý trùng, ghi muộn và dùng chung giữa ca. Chỉ công bố sau kiểm lại quyền và tài liệu. Giữ phiên bản báo cáo, nhận biết nguồn thay đổi và chặn xác nhận bản lỗi thời theo 006.
- FR08 · US3. Web phân biệt đang chờ, lỗi có thể thử lại, chưa hỗ trợ, thiếu, giả lập và AI thật. Chọn nguồn chuyển trang và tô đúng vùng. Đối chiếu nguồn không thay cho xác nhận của bác sĩ.
- NFR01 · Chỉ hồ sơ tổng hợp được duyệt, không lộ khóa/nội dung qua log, Git, máy khách trái quyền hoặc dịch vụ ngoài phạm vi. Chỉ dẫn trong PDF không có thẩm quyền.
- NFR02 · Một yêu cầu AI thông thường, tối đa hai lượt kể cả thử lại. Deadline cấu hình được, mặc định 30 giây gồm cả retry, hết hạn dừng công bố, không giữ kết nối dữ liệu trong lúc chờ AI.

## Thực thể và tiêu chí thành công

Hồ sơ thuộc một ca, có tối đa một kết quả hiện hành. Mục thuộc nhóm và dẫn tới chính hồ sơ đó. Báo cáo giữ bản chụp nguồn.

- SC1 · US1. Có ít nhất một lượt AI thật trên mẫu đủ năm nhóm đối chiếu được cả năm, kiểm riêng mẫu thiếu và phủ định. Tất cả ca âm trong quickstart G1 bị xử lý đúng. 100% mục hiển thị có nguồn, nhóm thiếu có trạng thái hợp lệ.
- SC2 · US2. G2 chứng minh không rò dữ liệu, không ghi đè muộn, không gọi lặp ngoài ngân sách, bảo toàn luồng 003/005/006.
- SC3 · US3. G3 hoàn tất cả hai chế độ, đúng trang và vùng với mọi mẫu chuẩn. G4 bắt buộc trước nghiệm thu.
- SC4 · Nghiên cứu sau MVP. F1 trích xuất trường ≥0,90 trên ≥100 hồ sơ kiểm thử độc lập. Đo riêng coverage và accuracy. MT3 giữ p95 ≤60 giây từ tải xong tối đa hai trang và một ảnh tới báo cáo sẵn sàng, ≥29/30 kịch bản và đủ hai phiên bản.

Giả định môi trường demo nghiên cứu tách biệt. Hoãn OCR, bố cục phức tạp, so sánh đối chứng và nghiệm thu KPI đến giai đoạn mở rộng. Không thêm MT2 thật, huấn luyện, RAG, dịch vụ mới hay thay nghiệp vụ hội chẩn.

## Bổ sung được giao 17/12/2026 · US1–3

- FR09 · US2–3. Kết quả mới ở Web và MedicalFact phải giữ phủ định đúng một lần, nhãn chưa chắc/mâu thuẫn và ngữ cảnh của mục có nguồn. Không sửa bản lưu cũ, đổi phiên bản để nhận biết kết quả cần chạy lại.
- FR10 · US1. Cho phép đối chứng A/B/C chỉ bằng replay nghiên cứu offline trên cùng phản hồi. Tách lỗi đã sửa khỏi giới hạn quan sát được, đếm cả ca không hỗ trợ. Chuẩn bị 24 ca development với nhãn dự thảo. Không suy rộng sang SC4. OCR và partial production vẫn hoãn.

## 18/12/2026 · US1 · FR11

Cho phép thu thập phản hồi thật theo danh sách SHA-256 tổng hợp được duyệt riêng cho nghiên cứu. Cùng phản hồi cho A/B/C, báo riêng tập parser đọc được và toàn development, chi phí live và replay. Nhãn dự thảo, không nghiệm thu SC4, không đổi production.

## FR12 · US1 · 18/12/2026

Đối chứng C+ chỉ offline trên cùng dữ liệu FR11. Giữ các kiểm tra an toàn, phân biệt bằng chứng tồn tại với đủ nghĩa. Kiểm riêng chủ thể người thân, cấu trúc “không những … mà còn …”, tiêu đề thuốc và ô ngày lấy mẫu. Không sửa nhãn. Chuẩn bị prompt ứng viên độc lập, chưa áp dụng Web hoặc tự gửi dữ liệu.

## FR13 · US1–3 · Prompt-first

Đo E0–E3 trên toàn tài liệu, cố định đầu vào và so cặp. Prompt v4 chỉ nghiên cứu. Kiểm chứng nhiều vùng độc lập, giữ đủ nguồn qua projection vào Report. Web hiện hành chỉ nhận một vùng, không triển khai contract mới trước checkpoint. Tách chỉ số nguồn, an toàn, inference và validator.

## FR14 · Tích hợp Prompt-first

Phê duyệt mới thay giới hạn research của FR13. Production v4 và E3, additional_citations tùy chọn qua JSONB và Report. Giữ bản thành công, không công bố partial như hoàn chỉnh. Phân biệt trang trắng và trang ảnh. Chỉ bật OCR khi đủ bằng chứng.
