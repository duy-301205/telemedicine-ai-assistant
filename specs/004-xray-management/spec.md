# Feature Specification — 004 X-ray Management

**Nhánh** — codex/update
**Ngày** — 2026-12-05
**Trạng thái** — Phạm vi đã duyệt ngày 2026-12-06, đang Planning.
**Mục tiêu** — Giai đoạn 1 tiếp nhận, lưu, xem riêng tư và mô phỏng phân tích X-quang ngực thẳng PA trong ca bệnh.

## User Scenarios & Testing

### US1 — Tiếp nhận, thay và xem ảnh (P1)

Người có quyền tiếp nhận và mở lại ảnh từ ca bệnh. Kiểm độc lập với ca trống và nhiều vai trò.

- **A1.1** — Ca trống hiển thị «Chưa có ảnh X-quang». Nộp PNG hoặc JPEG hợp lệ, xác nhận PA và mở lại ca sẽ thấy đúng ảnh và metadata.
- **A1.2** — Tệp giả định dạng, hỏng, ngoài giới hạn hoặc thiếu khai báo PA bị từ chối có lý do. Ca trống vẫn có thể nhận lượt tải hợp lệ tiếp theo.
- **A1.3** — Tải lại cùng byte hoặc ảnh khác vào ca đã có ảnh đều báo xung đột. Hai lượt đồng thời vào ca trống chỉ một lượt thành công. Lỗi ghi trước công bố giữ ca trống và cho phép thử lại.
- **A1.4** — Chủ ca và thành viên đủ điều kiện đọc ảnh và metadata. ADMIN, người ngoài ca và thành viên bị thu hồi bị chặn. Với phiên hợp lệ, ID ngoài quyền hoặc sai quan hệ ca–ảnh dùng cùng 404 như ID không tồn tại. Thu hồi commit trước công bố thì lượt ghi bị chặn.
- **A1.5** — Tệp thiếu hoặc sai toàn vẹn gây lỗi an toàn, không trả byte hỏng. Audit có đủ hành động và kết quả theo FR-007.

- **A1.6** — Người có quyền xác nhận thay ảnh khi chưa phân tích. Thành công cấp ID mới, ID cũ trả 404. Lỗi giữ nguyên ảnh cũ. Hai lượt thay cùng ID chỉ một lượt thành công. Nếu thay thắng lượt chạy trên ID cũ, lượt chạy cũ bị từ chối. Nếu lượt chạy được chấp nhận trước, yêu cầu thay nhận xung đột dù kết quả đang chạy, thành công, ngoài fixture hay thất bại. Yêu cầu chạy bị từ chối ở validation hoặc authorization không khóa thay.

### US2 — Yêu cầu phân tích Mock (P2)

Người có quyền chủ động chạy phân tích trên ảnh đã lưu. Kiểm độc lập với fixture, ảnh ngoài fixture và lỗi xử lý mô phỏng.

- **A2.1** — Ảnh mới có trạng thái `not_started`. Yêu cầu trên fixture trả `succeeded`, đúng ba điểm độc lập và thông tin Mock Provider. Mở lại, gọi lặp hoặc gọi đồng thời chỉ có một kết quả hiện hành.
- **A2.2** — Ảnh hợp lệ ngoài fixture trả `no_fixture`, với thông báo «Ảnh chưa được Mock AI hỗ trợ». Ảnh vẫn xem được. Yêu cầu lặp trả kết quả đã lưu với điểm và ROI vắng mặt.
- **A2.3** — Lỗi xử lý hoặc fixture sai cấu trúc trả `failed` và không công bố một phần kết quả. Lỗi tạm thời cho retry. Fixture lỗi phải được sửa trước khi retry có thể thành công. Ca thiếu ảnh không thể phân tích.
- **A2.4** — Người ngoài quyền không đọc, chạy hoặc retry phân tích. Thu hồi quyền commit trước khi ghi thì yêu cầu đang xử lý không công bố kết quả.

### US3 — Viewer và đối chiếu kết quả (P3)

Bác sĩ mở tab «Ảnh X-quang» để đối chiếu ảnh và các nhãn Mock. Kiểm độc lập với ca có một nhãn có ROI và một nhãn thiếu ROI.

- **A3.1** — Viewer và panel nằm cạnh nhau trên desktop, xếp dọc ở 390 px mà trang không cuộn ngang. Ảnh đúng tỷ lệ, có loading, empty, error.
- **A3.2** — Chọn nhãn làm nổi ROI của nhãn. Chọn ROI làm nổi nhãn. Zoom, pan, reset và resize giữ vùng ở cùng vị trí tương đối trên ảnh. Nhãn thiếu ROI vẫn xem được điểm.
- **A3.3** — Panel hiển thị ba tên song ngữ, trạng thái, điểm nếu có, nhãn «Mock AI» và cảnh báo «Kết quả mô phỏng chỉ hỗ trợ đối chiếu và không thay thế đánh giá của bác sĩ». Khi chuyển ca, đăng xuất hoặc nhận lỗi quyền, dọn ảnh, kết quả, overlay và bỏ qua phản hồi muộn. Thay ảnh cũng xóa điểm, ROI, lựa chọn và viewport cũ.

### Edge Cases

- Kiểm đúng ngưỡng và vượt từng ngưỡng byte, cạnh và tổng pixel. Tệp cắt cụt, ảnh nhiều khung hoặc lỗi giải mã bị từ chối.
- Hai ca có ảnh cùng byte được xét độc lập theo quyền. Phản hồi không tiết lộ dữ liệu ca khác.
- Sau gián đoạn, dọn tệp tạm và tệp mồ côi do lượt chưa hoàn tất. Giữ tệp được tham chiếu và tránh dọn tệp đang được ghi.
- Nhãn thiếu, điểm ngoài miền hoặc ROI sai biên làm fixture thất bại. ROI được chạm cạnh ảnh. Kiểm ảnh đứng, ngang và ảnh có hướng hiển thị khác hướng mã hóa.

## Requirements

### Functional Requirements

| ID | Yêu cầu | Kiểm chứng |
| --- | --- | --- |
| FR-001 | Kế thừa D1–D6 và guard 002 cho mọi đọc, ghi và phân tích. Kiểm quan hệ ca–ảnh–kết quả. Tái kiểm quyền ghi theo thứ tự giao dịch hiện hành. Giữ quy ước lỗi cùng 404 và báo lỗi an toàn. | A1.4, A2.4 |
| FR-002 | Một ảnh PNG hoặc JPEG tĩnh hiện hành mỗi ca theo D-01. Nhận diện từ byte và kiểm giải mã hợp lệ. Giới hạn 10 MiB dữ liệu tệp, mỗi cạnh ≤ 8.192, tổng ≤ 16.777.216 pixel. Kiểm giới hạn trước giải mã toàn ảnh. Filename, extension và MIME do client khai báo không quyết định định dạng. | A1.1–A1.3 |
| FR-003 | Yêu cầu người tải xác nhận ảnh là ngực thẳng PA. Lưu trạng thái khai báo cùng ảnh và trình bày rõ nguồn xác nhận. Kiểm tra định dạng chỉ xác nhận ảnh đọc được trong giới hạn. | A1.1–A1.2 |
| FR-004 | Lưu ID ảnh và ca, người tải, thời điểm, khai báo PA, định dạng, số byte, kích thước chuẩn, thông tin hướng, digest byte nhận và byte lưu và tham chiếu lưu riêng. Chỉ trả các trường công khai theo contract. MIME và dung lượng hiển thị mô tả biểu diễn được truy xuất. | A1.1, A1.4–A1.5, A3.2 |
| FR-005 | Dùng storage root cấu hình riêng ngoài vùng phục vụ tĩnh, định danh lưu trữ do hệ thống cấp, ngăn thoát root và từ chối symlink hoặc tệp bất thường. Chỉ cấp byte ảnh đã loại metadata nhúng nhạy cảm qua truy xuất xác thực sau kiểm tra toàn vẹn. Dùng kiểu nội dung đã kiểm chứng và Cache-Control no-store. Đường dẫn, digest và địa chỉ lưu riêng chỉ dùng nội bộ. | A1.4–A1.5 |
| FR-006 | Công bố ảnh và metadata nhất quán. Giữ ảnh và kết quả cũ khi trùng hoặc xung đột. Chỉ cho replace tường minh và có xác nhận UI trước khi phân tích được chấp nhận. Replace nhắm ID hiện hành, cấp ID mới khi thành công và chặn ID cũ. Retry luôn dùng cùng ảnh. Xử lý rollback, lượt thua do đồng thời, tệp tạm và tệp mồ côi sau gián đoạn. | A1.3, A1.5–A1.6 |
| FR-007 | Audit upload, replace, đọc byte ảnh, chạy và retry đã xác thực, gồm thành công, từ chối và lỗi. Ghi actor, action, thời điểm, kết quả và ID phù hợp chính sách. Loại ảnh, tên gốc, đường dẫn, digest, điểm, ROI, token và bí mật khỏi log. | A1.3–A1.6, A2.2–A2.4 |
| FR-008 | Chạy theo yêu cầu trên ảnh đã lưu. Provider nhận ảnh đã kiểm toàn vẹn và cung cấp đầu ra có cấu trúc, nguồn và phiên bản. Mock chỉ khớp hash chính xác của byte nguồn. Fixture có provenance và quyền sử dụng, dữ liệu phát triển dùng ảnh tổng hợp. | A2.1–A2.4 |
| FR-009 | Lưu trạng thái not_started, in_progress, succeeded, no_fixture hoặc failed của ảnh, tối đa một kết quả hiện hành. Trạng thái in_progress đánh dấu lượt chạy đã được chấp nhận và khóa thay ảnh trong phạm vi Feature 004. UI báo đang xử lý khi chờ. Gọi lặp dùng lại succeeded và no_fixture. Lỗi tạm thời cho retry. Lượt lỗi đồng thời không ghi đè kết quả dùng lại được. | A2.1–A2.4 |
| FR-010 | Kết quả thành công có đúng Cardiomegaly (Tim to), Pleural Effusion (Tràn dịch màng phổi), Lung Opacity (Đám mờ phổi). Mỗi nhãn có một điểm hữu hạn độc lập trong [0,1], không yêu cầu tổng bằng 1. Hiển thị điểm thô, không gán dương/âm. Chỉ succeeded có điểm hoặc ROI. | A2.1–A2.3, A3.3 |
| FR-011 | Dùng ROI chữ nhật tùy chọn theo nhãn, mỗi ROI có ID và x,y,width,height theo kích thước ảnh đã áp dụng hướng hiển thị. Gốc trên trái, x sang phải, y xuống dưới, kích thước dương và hình nằm trọn trong [0,1]². Overlay tính theo vùng ảnh thực sau fit, dùng cùng transform với ảnh khi zoom, pan, reset và resize. Đồng bộ chọn ROI và nhãn. | A2.3, A3.2 |
| FR-012 | Thêm tab «Ảnh X-quang» trong Case-centric Workspace, dùng design system hiện hành. Hỗ trợ fit, zoom, pan khi ảnh vượt vùng xem và reset, panel song ngữ và cảnh báo A3.3. Xóa trạng thái cũ khi thay ảnh hoặc chuyển ca. | A3.1–A3.3 |

### Non-functional Requirements

- **NFR-001** — Tất cả phản hồi ảnh và phân tích có no-store. Ma trận quyền phải chặn mọi lượt ngoài quyền và ảnh lỗi toàn vẹn không trả byte.
- **NFR-002** — Áp dụng giới hạn byte và pixel kể cả khi client bỏ qua UI hoặc thiếu khai báo kích thước. Ảnh ngoài giới hạn không được giải mã đầy đủ hoặc công bố.
- **NFR-003** — Tab, điều khiển và nhãn/ROI thao tác được bằng bàn phím, có tên truy cập và focus nhìn thấy ở desktop và 390 px.
- **NFR-004** — Development và verification chỉ dùng dữ liệu tổng hợp có provenance. Không đưa VinDr-CXR hoặc dữ liệu hạn chế vào Git hay fixture runtime.

### Key Entities

- **Ảnh nguồn và metadata** — Biểu diễn lưu riêng bất biến theo ID và thuộc tính FR-004. Byte đầu vào dùng để xác định fixture trước khi bỏ metadata nhúng.
- **Kết quả phân tích** — Liên kết ảnh, trạng thái, thời điểm, provider và phiên bản. Cấu trúc cho 005 đọc cùng dự đoán và ROI. Boundary đủ để 008 cung cấp phiên bản mô hình và đầu ra thật sau này.
- **Dự đoán và ROI** — Ba điểm theo nhãn và vùng quan tâm tùy chọn để đối chiếu. ROI Mock biểu diễn vùng quan tâm minh họa.
- **Fixture và sự kiện audit** — Catalog theo hash có provenance và bản ghi truy vết đã giảm thiểu dữ liệu.

## Success Criteria

### Measurable Outcomes

| ID | Kết quả nghiệm thu Web + Mock | Bằng chứng |
| --- | --- | --- |
| SC-001 | Hai định dạng hợp lệ tải và mở lại được. Mọi mẫu sai định dạng, hỏng, thiếu xác nhận hoặc vượt ngưỡng bị từ chối. Hai lượt tải đồng thời lưu đúng một ảnh. Thay đúng theo A1.6, gồm cả hai thứ tự replace/analyze. | A1.1–A1.3, A1.6, NFR-002 |
| SC-002 | Kiểm đủ chủ ca, thành viên hợp lệ, ADMIN, ngoài ca, sai liên kết, phiên bị thu hồi, mất quyền trước ghi và lỗi toàn vẹn. Không có lượt trái quyền nhận nội dung. ID ảnh đã thay không đọc được. Audit đủ sự kiện FR-007 và không có dữ liệu bị cấm. | A1.4–A1.5, A2.4, NFR-001 |
| SC-003 | Kiểm đủ năm trạng thái, kể cả in_progress. Mọi fixture hợp lệ trả đúng ba điểm định trước. Ảnh ngoài fixture vẫn xem được. Không có điểm hoặc ROI ở no_fixture và failed. | A2.1–A2.3, NFR-004 |
| SC-004 | Trên desktop và 390 px, thao tác chính dùng được bằng chuột và bàn phím. ROI bám vùng tham chiếu khi fit, zoom, pan, resize, reset với hai tỷ lệ ảnh và một trường hợp xoay. Cảnh báo hiển thị và dữ liệu cũ được dọn theo A3.3. | A3.1–A3.3, NFR-003 |

## Assumptions

- Prototype dùng xác nhận PA của người tải. Chuyên gia duyệt thuật ngữ và nhận định theo constitution.
- Zoom ngoài phạm vi được hiểu là dịch vụ hội chẩn của Feature 006. Zoom ảnh thuộc US3.
- MT2 giữ mục tiêu nghiên cứu Macro-AUROC ≥ 0,85, sensitivity ≥ 0,85 tại specificity ≥ 0,75, ngưỡng từng nhãn chốt trên validation và ít nhất 90% nhận định báo cáo được chuyên gia đánh giá có căn cứ. Các SC nghiệm thu luồng Web + Mock.

## Out of Scope

Nhiều ảnh hiện hành, lịch sử phiên bản đầy đủ, xóa tùy ý, thay sau khi phân tích bắt đầu, DICOM, PACS, FHIR, OCR, báo cáo, Zoom hội chẩn, brightness/contrast và fullscreen. Real AI, training, đánh giá lâm sàng, Grad-CAM thật, pipeline mô hình, Feature 005–009, Redis/Celery, GPU, cloud storage.

## Dependencies

- [001 Foundation](../001-foundation/spec.md) cung cấp môi trường và CI. [002 Authentication](../002-authentication-user-management/spec.md) cung cấp phiên, vai trò và trạng thái tài khoản.
- [003 D1–D6](../003-medical-record/plan.md#resource-authorization-d1d6), [OpenAPI](../003-medical-record/contracts/medical-record.openapi.json) và Case-centric Workspace. Kế thừa lưu trữ riêng tư và quy ước giao dịch của PDF, Mock theo hash và design system. Chọn cách tái sử dụng đúng mức tại Plan.
- PR #20 và #21 đã merge. Ba job Required CI trên 986d5fa đều thành công và tree của main từ GitHub trùng tree của HEAD. [PR #20](https://github.com/duy-301205/telemedicine-ai-assistant/pull/20) · [PR #21](https://github.com/duy-301205/telemedicine-ai-assistant/pull/21) · [CI 47543077286](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47543077286)
- [T028](../003-medical-record/tasks.md) đã đóng theo xác nhận người dùng trên 986d5fa ngày 2026-12-06.

## Quyết định đã duyệt ngày 2026-12-06

| ID | Vấn đề | Đề xuất và lý do | Trade-off | Duyệt |
| --- | --- | --- | --- | --- |
| D-01 | Phạm vi ảnh | Một ảnh hiện hành mỗi ca. Cho phép thay trước khi bắt đầu phân tích. PNG/JPEG tĩnh, người tải xác nhận PA. Khớp luồng một ảnh của PROJECT. | Giảm độ phức tạp. Không có chuỗi ảnh, dữ liệu DICOM hoặc lịch sử đầy đủ. PA dựa vào khai báo. | Đã duyệt |
| D-02 | Giới hạn và metadata | 10 MiB, mỗi cạnh ≤ 8.192, tổng ≤ 16.777.216 pixel. Metadata tối thiểu FR-004 đủ truy vết và ánh xạ hướng. | Ảnh lớn cần giảm kích thước. Plan kiểm khả năng vận hành trong prototype. | Đã duyệt |
| D-03 | Trigger và ảnh ngoài fixture | Chạy thủ công, tái dùng kết quả và hiển thị no_fixture riêng. | Thêm thao tác nhưng tránh chạy khi chỉ mở ca. | Đã duyệt |
| D-04 | Điểm Mock | Hiển thị điểm độc lập, chưa dùng ngưỡng hoặc trạng thái dương/âm. | Giữ đầu ra đơn giản, chưa lọc ngưỡng. | Đã duyệt |
| D-05 | ROI và viewer | ROI chữ nhật theo hướng hiển thị, fit/zoom/pan/reset. Hoãn brightness/contrast và fullscreen. | Đủ đối chiếu cơ bản. Hình chữ nhật biểu diễn thô vùng quan tâm. | Đã duyệt |
| D-06 | Audit | Ghi đọc byte, upload, replace, analyze và retry, giữ metadata sự kiện tối thiểu. | Lượt xem tăng số bản ghi. Áp dụng guard cho đọc metadata và kết quả. | Đã duyệt |
