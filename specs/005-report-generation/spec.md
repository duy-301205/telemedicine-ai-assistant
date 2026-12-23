# Feature Specification: Report Generation

**Feature Branch**: `codex/update`
**Created**: 2026-12-06
**Status**: Đã duyệt R01–R07 ngày 2026-12-06. Sẵn sàng cho Planning.
**Input**: Feature 005 tổng hợp bằng chứng hồ sơ và X-quang thành báo cáo sơ bộ và checklist trong Giai đoạn 1 — Web + Mock AI.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Tổng hợp bằng chứng và tạo báo cáo (Priority: P1)

Bác sĩ cần xem các dữ kiện đã có và việc còn phải chuẩn bị trước hội chẩn. Kiểm thử độc lập bằng các ca tổng hợp có đủ, thiếu một phần và thiếu toàn bộ kết quả.

| ID | Cho trước | Khi | Kết quả |
| --- | --- | --- | --- |
| A1.1 | Ca có hai nguồn hợp lệ | Bác sĩ tạo báo cáo | Năm nhóm hồ sơ và ba điểm Mock được lấy đúng từ ca và phiên bản nguồn, kèm tham chiếu, ROI nếu có và provenance |
| A1.2 | Chỉ một nguồn hợp lệ hoặc các trạng thái nguồn khác nhau | Bác sĩ xem trạng thái và thử tạo | Một nguồn hợp lệ cho phép tạo báo cáo có nhãn thiếu nguồn. Thiếu cả hai thì chặn tạo và chỉ rõ lý do từng nguồn |
| A1.3 | Cùng nguồn và bộ quy tắc, hoặc hai ca có dữ liệu khác nhau | Tạo và đối chiếu kết quả | Cùng đầu vào cho nội dung tổng hợp và checklist tương đương. Mỗi ca chỉ chứa dữ kiện của chính ca đó. Checklist có mục chuẩn bị tương ứng với dữ liệu thiếu hoặc chưa xác minh |
| A1.4 | Có yêu cầu lặp, lượt tạo thất bại hoặc hai lượt cạnh tranh | Thử lại, tạo đồng thời hoặc thu hồi quyền trước khi lưu | Cùng tập nguồn và cùng định danh/phiên bản bộ tạo trả cùng bản. Không xuất hiện báo cáo dở dang hoặc bản trùng. Bản đang có vẫn đọc được nếu lượt tạo lại thất bại. Ghi bị từ chối nếu quyền đã bị thu hồi |

### User Story 2 - Nhận diện bản báo cáo và thay đổi nguồn (Priority: P2)

Bác sĩ cần biết bản nào được tạo từ dữ liệu nào để chọn tài liệu hội chẩn. Kiểm thử độc lập bằng báo cáo mẫu đã lưu và nguồn đã đổi.

| ID | Cho trước | Khi | Kết quả |
| --- | --- | --- | --- |
| A2.1 | Đã có bản sơ bộ, nguồn mới sẵn sàng hoặc thay đổi sau retry | Mở lại báo cáo | Bản đã lưu vẫn nguyên vẹn, hiển thị cảnh báo nguồn đã đổi và ghi nhận đúng nguồn tại thời điểm tạo. Mở tab không kích hoạt tạo lại |
| A2.2 | Tập nguồn hoặc định danh/phiên bản bộ tạo đã đổi và chưa có bản lưu tương ứng | Bác sĩ chủ động tạo lại từ trạng thái đang xem | Có bản sơ bộ mới sau khi tạo thành công, bản trước vẫn truy vết được. Yêu cầu dựa trên trạng thái cũ nhận thông báo tải lại nếu lượt khác đã công bố bản mới |
| A2.3 | Nguồn đã thay hoặc quyền nguồn bị thu hồi | Mở tham chiếu cũ | Chỉ mở đúng phiên bản nguồn khi còn tồn tại và còn quyền. Khi không mở được, hiển thị trạng thái phù hợp, không trỏ sang nguồn thay thế |
| A2.4 | Tập nguồn và bộ tạo trùng một bản lịch sử | Bác sĩ chủ động tạo lại | Bản lịch sử tương ứng trở thành bản hiện hành, giữ nguyên định danh, nội dung và thời điểm tạo. Số bản lưu không tăng |

### User Story 3 - Xem bằng chứng và xuất báo cáo (Priority: P3)

Người dùng có quyền cần đọc báo cáo trong ca và lấy đúng bản để chuẩn bị hội chẩn. Kiểm thử độc lập bằng bản sơ bộ mẫu chứa tiếng Việt, nguồn khả dụng và nguồn không thể mở.

| ID | Cho trước | Khi | Kết quả |
| --- | --- | --- | --- |
| A3.1 | Có bản sơ bộ dài trên hai trang PDF và bác sĩ được phép xuất | Chọn một phiên bản để xuất PDF và JSON | Hai tệp khớp phiên bản đã chọn và có định danh, phiên bản, thời điểm tạo, trạng thái sơ bộ, bằng chứng được phép, provenance và cảnh báo Mock. PDF đọc đúng tiếng Việt qua nhiều trang |
| A3.2 | Người xem là STAFF có membership, ADMIN, người ngoài ca hoặc thành viên bị thu hồi | Thử từng thao tác trực tiếp, kể cả dùng mã của ca khác | STAFF có membership được xem bản hiện hành, lịch sử, bản cụ thể và bằng chứng theo quyền. Lượt tạo, tạo lại và xuất của STAFF bị chặn. ADMIN, người ngoài ca và người đã mất quyền bị chặn, không lộ nội dung hoặc tệp |
| A3.3 | Mở tab khi đang tải, chưa có báo cáo, gặp lỗi, mất quyền hoặc chuyển sang ca khác | Tương tác trên desktop và màn hình rộng 390 px | Hiện trạng thái tương ứng và thao tác phù hợp. Kết quả đến muộn của ca hoặc phiên cũ không xuất hiện. Citation và ROI khả dụng mở đúng vị trí nguồn |
| A3.4 | Có các lượt tạo, tạo lại, xuất thành công, thất bại hoặc bị từ chối | Kiểm tra audit theo quyền | Ghi đúng hành động, thời điểm, kết quả, actor và định danh khi xác định được. Nội dung báo cáo, hồ sơ, ảnh và bí mật vắng mặt trong log |

### Edge Cases

- Ảnh chưa phân tích bị thay. Báo cáo giữ định danh ảnh và trạng thái tại thời điểm tạo, đánh dấu nguồn đã đổi và không mở ảnh mới bằng tham chiếu cũ.
- Extraction hoặc analysis hoàn tất giữa lúc tạo. Báo cáo chỉ dùng một tập nguồn nhất quán. Nếu tập đã chọn không còn hiện hành trước khi công bố, yêu cầu tải lại và thử lại.
- Kết quả có dữ kiện hợp lệ nhưng thiếu citation hoặc ROI. Thiếu citation khiến dữ kiện hồ sơ tương ứng không đủ căn cứ để đưa thành nhận định. ROI có thể vắng mặt theo nguồn và không được suy diễn.
- Hai lượt tạo cùng tập nguồn, phiên cũ thao tác hoặc thu hồi đồng thời. Kiểm tra ở thời điểm công bố, báo xung đột nếu yêu cầu dựa trên bản hiện hành đã cũ và bảo toàn bản hiện tại.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Yêu cầu dự thảo | Nghiệm thu |
| --- | --- | --- |
| FR-001 | Chỉ tổng hợp nguồn của cùng ca. Phân biệt chưa tải, chưa phân tích, đang xử lý, thiếu dữ kiện trong nguồn hợp lệ, thiếu fixture, xử lý lỗi và hợp lệ. Cho tạo khi ít nhất một nguồn có kết quả hợp lệ. | A1.1–A1.2 |
| FR-002 | Báo cáo có định danh ca tối thiểu, năm nhóm hồ sơ gồm triệu chứng, tiền sử, thuốc, dị ứng và thời điểm xét nghiệm, kết quả X-quang, bằng chứng, mục thiếu hoặc chưa xác minh, mục cần bác sĩ xem lại, checklist, trạng thái, provenance và cảnh báo giới hạn. | A1.1–A1.3, A3.1 |
| FR-003 | Mỗi nhận định Mock có tham chiếu bằng chứng tương ứng. Mục thiếu dữ liệu hiển thị trạng thái thiếu và không phát sinh nhận định hoặc nguồn giả. Lưu định danh phiên bản trích xuất, ảnh và lượt phân tích, nhà cung cấp và phiên bản sẵn có, cùng định danh và phiên bản bộ tạo báo cáo. Giữ nguyên điểm Mock của Cardiomegaly, Pleural Effusion và Lung Opacity, cùng ROI khi nguồn có. Trình bày ROI là vùng quan tâm, tránh gán ý nghĩa tổn thương và không áp ngưỡng lâm sàng. | A1.1–A1.3, A2.1–A2.3 |
| FR-004 | Cùng đầu vào và quy tắc cho cùng nội dung Mock. Checklist chỉ nhắc chuẩn bị tài liệu, xử lý phần thiếu hoặc chưa xử lý và rà soát bằng chứng chưa xác minh. Nội dung chuyên môn, nếu được bổ sung theo phạm vi đã duyệt, cần chuyên gia duyệt trước khi dùng trong đánh giá lâm sàng. Báo cáo không sinh chỉ định, kê đơn hoặc chẩn đoán xác định. | A1.2–A1.3 |
| FR-005 | Mỗi ca có một bản sơ bộ hiện hành và giữ các bản sơ bộ đã công bố trước đó. Bản đã công bố là bất biến. Chỉ tạo lại theo yêu cầu chủ động khi tập nguồn hoặc định danh/phiên bản bộ tạo thay đổi. Nếu đã có bản cùng tập nguồn và cùng định danh/phiên bản bộ tạo, dùng lại bản đó thay vì tạo bản trùng. Lượt tạo lại thành công đặt bản tương ứng làm hiện hành tối đa một lần và giữ các bản đã lưu. Mở tab không kích hoạt tạo lại. Yêu cầu cũ hoặc nguồn thay giữa lúc xử lý nhận hướng dẫn tải lại. | A1.4, A2.1–A2.2, A2.4 |
| FR-006 | Áp dụng D1–D6 và quyền hiện hành trên mỗi thao tác và tài nguyên liên quan. Bác sĩ phụ trách và DOCTOR có membership được tạo, tạo lại, xem bản hiện hành, xem lịch sử và bản cụ thể, mở bằng chứng, xuất PDF/JSON. STAFF có membership được xem bản hiện hành, lịch sử và bản cụ thể, mở bằng chứng. STAFF không được tạo, tạo lại hoặc xuất. ADMIN thiếu quyền lâm sàng. Tái kiểm quyền và tính nhất quán trước công bố, tái kiểm quyền trước phát hành tệp, kiểm tra quyền nguồn khi mở trích dẫn. | A1.4, A2.3, A3.2 |
| FR-007 | Tab “Báo cáo hội chẩn” nằm trong workspace của ca. Hiển thị trạng thái nguồn, bản hiện hành và bản trước, bằng chứng, checklist, thao tác theo quyền và lỗi có hướng xử lý. Citation mở đúng trang/vùng trích dẫn, ROI mở đúng ảnh/vùng. Tham chiếu không khả dụng hiện trạng thái, bỏ liên kết. | A2.1–A2.3, A3.3 |
| FR-008 | Xuất bản sơ bộ đã lưu qua tải riêng tư dưới dạng PDF và JSON theo đúng phiên bản được chọn. Cả hai có định danh, phiên bản và thời điểm tạo, hiển thị trạng thái sơ bộ Mock, bằng chứng và provenance được phép, cùng cảnh báo giới hạn. PDF hỗ trợ Unicode tiếng Việt và phân trang theo nội dung đầu ra, kể cả trên hai trang. PDF sơ bộ nhóm theo nội dung, ghi trạng thái nguồn và tách phần đối chiếu ra cuối. Mã ca rút gọn trên trang, định danh đầy đủ trong metadata và JSON. | A3.1–A3.2 |
| FR-009 | Audit tạo, tạo lại, xuất và truy cập bị từ chối theo chuẩn hiện hành. Ghi hành động, actor, định danh đích khi xác định được, thời điểm và kết quả. | A3.4 |

### Non-Functional Requirements

- **NFR-001** — Bảo vệ dữ liệu riêng tư, chống CSRF theo quy ước hiện hành, không cache phản hồi nhạy cảm (no-store), kiểm tra cách ly chéo ca, không tạo URL tải công khai và không đưa token vào URL. Loại dữ liệu vượt quyền khỏi bản xuất, từ chối xuất nếu việc loại bỏ khiến bản xuất không còn trung thực với bản đã chọn. Không ghi nội dung nguồn, báo cáo hay bí mật vào log. Lỗi không tiết lộ sự tồn tại của tài nguyên ngoài quyền. Đối chiếu A2.3, A3.2, A3.4.
- **NFR-002** — Giữ layout và Design System hiện có. Luồng đọc và thao tác chính dùng được ở desktop và 390 px. Dọn trạng thái khi chuyển ca, đăng xuất hoặc mất quyền và bỏ phản hồi cũ. Đối chiếu A3.3.
- **NFR-003** — Giữ tính nhất quán khi lỗi hoặc thao tác đồng thời. Bản đang đọc và tệp xuất phải chỉ tới một phiên bản đã công bố. Đối chiếu A1.4, A2.2, A3.1.

### Key Entities *(include if feature involves data)*

- **Tập nguồn báo cáo** — Ca, định danh và phiên bản nguồn đã dùng, trạng thái từng nguồn lúc tạo, bằng chứng, provenance và phiên bản quy tắc. Giữ đủ dữ kiện truy vết mà không khôi phục hoặc cấp lại quyền đọc ảnh và hồ sơ cũ.
- **Bản báo cáo sơ bộ** — Phiên bản bất biến thuộc ca, tập nguồn, actor khởi tạo, thời điểm, nội dung Mock và checklist. Một bản hiện hành sau mỗi lượt công bố thành công.
- **Tham chiếu bằng chứng** — Liên kết nhận định tới dữ kiện và vị trí tài liệu hoặc ảnh/ROI tương ứng. Khả năng mở thay đổi theo quyền và sự tồn tại của nguồn.
- **Bản xuất và audit** — Tệp dựng từ một phiên bản xác định, và sự kiện ghi metadata thao tác trong phạm vi được phép.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — 100% nhận định Mock trong bộ ca tổng hợp đủ nguồn, thiếu nguồn và nguồn lỗi khớp dữ kiện và phiên bản nguồn. Mọi mục thiếu có lý do và không có dữ kiện bù giả. Bộ kiểm thử bao phủ mọi trạng thái FR-001.
- **SC-002** — 100% lần thử ngoài quyền trong ma trận vai trò, sai ca, sai nguồn, phiên hết hiệu lực và thu hồi trước công bố bị chặn đúng hành động, với 0 nội dung hoặc tệp tiết lộ trái quyền. Mọi loại hành động FR-009 được kiểm tra audit.
- **SC-003** — Kiểm từng trường hợp tạo trùng, nguồn đổi, dùng lại bản lịch sử, retry, lỗi tạo lại và yêu cầu cũ. Mỗi kịch bản giữ tối đa một bản hiện hành, 0 bản đã công bố bị đổi nội dung và 0 lượt ghi cũ ghi đè âm thầm.
- **SC-004** — 100% mẫu xuất kiểm thử khớp bản đã chọn về nội dung được phép, định danh, phiên bản, thời điểm tạo, trạng thái, bằng chứng, provenance và cảnh báo. Có ít nhất một mẫu PDF trên hai trang chứa tiếng Việt đối chiếu với JSON.
- **SC-005** — Chạy đủ ba luồng A1–A3 trên dữ liệu tổng hợp. Trên desktop và 390 px, người kiểm thử hoàn thành luồng tạo, mở bằng chứng và xuất ở ca hợp lệ, đồng thời nhận ra trạng thái sơ bộ và giới hạn sử dụng.
- **SC-006** — Ghi thời gian từ lúc người dùng yêu cầu tạo đến khi bản sơ bộ đọc được trên bộ ca tổng hợp đã mô tả. Ghi số lượt, môi trường, p95 và thời điểm bắt đầu/kết thúc. Số đo riêng của 005 được báo cáo cùng kết quả Web + Mock.

### Research KPI alignment

- MT1 giữ F1 ≥0,90 trên ≥100 hồ sơ kiểm thử và 100% thông tin hiển thị có vị trí nguồn hoặc trạng thái “Chưa có dữ liệu”.
- MT2 giữ macro-AUROC ≥0,85 cho ba nhãn, mục tiêu sensitivity ≥0,85 tại specificity ≥0,75 với ngưỡng chốt trên validation, và ≥90% nhận định báo cáo được chuyên gia đánh giá có căn cứ.
- MT3 giữ ≥95% trong 30 kịch bản (ít nhất 29/30), báo cáo sẵn sàng p95 ≤60 giây tính từ khi tải xong tối đa hai trang hồ sơ và một ảnh, cùng yêu cầu lưu bản AI và bản bác sĩ xác nhận. Các chỉ số MT1–MT3 là mục tiêu nghiên cứu. SC-006 bắt đầu đồng hồ ở một mốc khác và chỉ đo luồng tạo báo cáo Web + Mock.

## Assumptions

- Dùng dữ liệu tổng hợp, cùng một ca và quyền hiện hành của Feature 002–004. Quy tắc Mock xác định phục vụ nghiệm thu phần mềm.
- Người dùng đã duyệt R01–R07 và chấp thuận chuyển Planning sau closure Feature 004. Lựa chọn về thư viện PDF, mô hình lưu và hợp đồng tích hợp thuộc Planning.

### Dependencies

- [Feature 002](../002-authentication-user-management/spec.md) cung cấp vai trò, phiên, CSRF và audit. [Feature 003](../003-medical-record/spec.md) cung cấp ca, hồ sơ, extraction, citation, workspace và [D1–D6](../003-medical-record/plan.md#resource-authorization-d1d6).
- [Feature 004](../004-xray-management/spec.md) cung cấp lifecycle ảnh/kết quả, điểm Mock, provenance, ROI Viewer và lưu trữ riêng. PR #22 đã merge. T023/T024 đã đóng theo hồ sơ nghiệm thu tự động trên 617ad4d.
- Feature 006 dùng báo cáo có định danh và nguồn truy vết được. Quy trình phân công kỹ thuật áp dụng theo AGENTS và được chi tiết ở Planning sau khi chốt phạm vi.

### Out of Scope

- Real LLM, AI hồ sơ hoặc X-quang thật, RAG/vector database, chẩn đoán, điều trị, kê đơn, Zoom/Meeting SDK, FHIR, Feature 006–009, Redis/Celery, microservices và hạ tầng mới.
- Giữ workspace theo ca, layout và Design System hiện hành. Feature 006 phụ trách bác sĩ review, chỉnh sửa, xác nhận, lưu và xuất bản xác nhận, attribution cho nội dung bác sĩ, hội chẩn Zoom nhúng với Meeting Link dự phòng và lưu kết quả hội chẩn. Định hướng quyền xác nhận tại 006 là bác sĩ phụ trách ca.

### Traceability R01–R07

| ID | Quyết định nghiệp vụ | Đối chiếu |
| --- | --- | --- |
| R01 | 005 phụ trách tổng hợp, tham chiếu, checklist, lịch sử và xuất bản sơ bộ. Luồng bác sĩ review, chỉnh sửa và xác nhận thuộc 006. | US1–US3, Out of Scope, PROJECT |
| R02 | Tạo khi ít nhất một nguồn hợp lệ và nêu lý do cho phần thiếu. Chặn khi cả hai nguồn chưa có kết quả hợp lệ. | FR-001, A1.2, SC-001 |
| R03 | Kế thừa D1–D6. DOCTOR có quyền ca được tạo, tạo lại và xuất. DOCTOR và STAFF đủ quyền được xem, tra lịch sử và mở bằng chứng. | FR-006, NFR-001, A3.2, SC-002 |
| R04 | Một bản AI hiện hành, lịch sử bất biến. Chỉ tạo lại chủ động. Dùng lại bản cùng tập nguồn và cùng bộ tạo. | FR-005, A1.4, A2.1–A2.2, A2.4, SC-003 |
| R05 | Cố định tập nguồn và provenance. Cảnh báo khi nguồn đổi, giữ nguyên lịch sử và kiểm quyền khi mở nguồn. | FR-003, FR-005, FR-007, A2.1–A2.3, SC-003 |
| R06 | Checklist từ dữ liệu thiếu, chưa xử lý hoặc chưa xác minh. Mỗi nhận định có bằng chứng. Quy tắc chuyên môn cần chuyên gia duyệt trước đánh giá lâm sàng. | FR-003–FR-004, A1.1–A1.3, SC-001 |
| R07 | DOCTOR đủ quyền xuất PDF/JSON của bản sơ bộ. Tệp giữ định danh, phiên bản, thời điểm tạo, trạng thái, provenance, cảnh báo và bằng chứng theo quyền. | FR-008, NFR-001, A3.1–A3.2, SC-004 |
