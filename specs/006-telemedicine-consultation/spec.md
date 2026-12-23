# Feature Specification: Telemedicine Consultation

**Feature Branch** — codex/update

**Created** — 2026-12-07

**Status** — Đã chốt nghiệp vụ ngày 2026-12-07. D006-01 A, D006-02 A và D006-03 A đã được người dùng phê duyệt.

**Input** — Yêu cầu Feature 006 và phạm vi Zoom được duyệt trong PROJECT.md ngày 2026-12-06.

## User Scenarios & Testing *(mandatory)*

### US1 — Duyệt, chỉnh sửa và xác nhận báo cáo (P1)

Bác sĩ đối chiếu một phiên bản AI cụ thể với bằng chứng, lưu nhận định của mình và có thể xuất lại bản xác nhận. **Kiểm thử độc lập** — Dùng một ca tổng hợp với hai bản AI và hai bác sĩ đủ quyền, không cần Zoom.

| ID | Cho trước và thao tác | Kết quả mong đợi |
| --- | --- | --- |
| A1.1 | Bác sĩ chọn bản AI cụ thể trong ca, mở bằng chứng, sửa và lưu nháp | Nháp gắn đúng phiên bản. Nội dung bác sĩ và AI có nguồn gốc riêng. Bản AI và bằng chứng gốc bất biến. |
| A1.2 | Tác giả xác nhận nháp hiện hành rồi xem lịch sử và xuất | Lưu riêng bản xác nhận bất biến có tác giả, thời điểm và nguồn gốc. PDF/JSON chứa đúng bản và trạng thái bằng chứng, PDF đọc rõ tiếng Việt. |
| A1.3 | Nguồn bị thay hoặc AI tạo lại. Bác sĩ xác nhận nháp cũ, xem bản đã xác nhận rồi thay báo cáo ghim trong phiên Chuẩn bị | Chặn xác nhận nháp stale. Bản xác nhận cũ vẫn tra cứu và xuất theo quyền, kèm cảnh báo. Chỉ bản xác nhận mới đủ điều kiện thay báo cáo ghim. Nguồn đã mất hiển thị trạng thái phù hợp. |
| A1.4 | Hai bác sĩ xác nhận cạnh tranh, hai phiên sửa cùng nháp, hoặc quyền bị thu hồi giữa chừng | Chặn lượt ghi xung đột, không nhân đôi và không ghi hay phát tệp sau khi mất quyền. Người còn quyền có thể đọc lại và đối chiếu nội dung đang soạn. |

### US2 — Mở và tham gia hội chẩn trên ca (P1)

Chủ trì mở hội chẩn từ báo cáo đã xác nhận. Bác sĩ được phép tham gia và xem dữ liệu ca trong workspace. **Kiểm thử độc lập** — Chuẩn bị ca có bản xác nhận, chủ trì, DOCTOR member, STAFF member và người ngoài ca. Dùng cuộc họp thử trên cấu hình Spike xác nhận.

| ID | Cho trước và thao tác | Kết quả mong đợi |
| --- | --- | --- |
| A2.1 | Bác sĩ phụ trách liên kết và bắt đầu với bản xác nhận hiện hành. DOCTOR member tham gia | Phiên gắn đúng ca và bản xác nhận. Trên desktop hỗ trợ, camera, mic, video và chia sẻ màn hình hoạt động. Người có quyền xem hồ sơ, X-quang/ROI, hai loại báo cáo và checklist. |
| A2.2 | Nhúng lỗi, thiết bị không tương thích hoặc người dùng từ chối quyền thiết bị | Có thông báo phù hợp và Meeting Link cho người đủ quyền. Link mở đúng cuộc họp, người dùng có thể quay về ca. Trạng thái nghiệp vụ giữ nguyên. |
| A2.3 | STAFF, ADMIN, người ngoài ca hoặc phiên/tài khoản mất hiệu lực thử xem metadata, dùng ID chéo ca hoặc xin quyền host | Áp đúng ma trận vai trò và D1–D6. Không cấp dữ liệu, link hoặc quyền host trái phép. |
| A2.4 | Người tham gia mất quyền, đóng tab, rời Zoom hoặc đổi ca | Yêu cầu mới bị chặn nếu mất quyền, dọn workspace khi phát hiện mất quyền hoặc đổi ca. Rời Zoom/đóng tab không tự đóng hội chẩn. |

### US3 — Lưu kết quả và tra lịch sử (P1)

Chủ trì lưu ghi chú và kết quả vào ca rồi kết thúc hội chẩn. **Kiểm thử độc lập** — Dựng phiên đang mở có bản xác nhận đã ghim, kiểm lưu, kết thúc và lịch sử với trạng thái Zoom giả lập.

| ID | Cho trước và thao tác | Kết quả mong đợi |
| --- | --- | --- |
| A3.1 | Chủ trì lưu ghi chú, kết thúc với kết quả hợp lệ rồi xem lịch sử | Đúng ca, phiên, bản xác nhận, người lưu và thời điểm. Lịch sử phân biệt trạng thái nghiệp vụ và trạng thái Zoom quan sát được. |
| A3.2 | Gửi lặp, tạo phiên thứ hai, yêu cầu đóng thiếu kết quả, thử ghi sai quyền hoặc mở lại | Không nhân đôi phiên/kết quả. Chặn chuyển trạng thái sai hoặc sai quyền. Phiên kế tiếp có ID mới. |
| A3.3 | Tạo/bắt đầu gặp lỗi giữa chừng hoặc phản hồi lưu bị mất | Đọc lại trạng thái trước khi thử tiếp, giữ dữ liệu đã lưu. Audit có người, ca, đối tượng, hành động, thời điểm và kết quả, không chứa nội dung nhạy cảm. |

### Edge Cases

- Workspace desktop giữ Zoom panel trong container, không gây horizontal overflow và giữ các viewer/Design System hoạt động. Đổi ca, unmount hoặc logout phải cleanup SDK. Mobile dùng Meeting Link theo giới hạn Component View. Đóng tab Zoom không tự kết thúc nghiệp vụ hội chẩn.

- Nguồn đổi trước xác nhận hoặc bắt đầu. Báo stale, yêu cầu duyệt lại trước khi mở phiên. Phiên đã mở giữ bản đã ghim và hiện cảnh báo. Không chuyển citation sang nguồn mới.
- Zoom chưa rõ trạng thái, token hết hạn hoặc host bị từ chối. Báo lý do an toàn, chỉ cấp lại quyền theo kiểm tra hiện tại. Đóng tab hoặc rời Zoom không suy ra cuộc họp đã kết thúc.
- Quyền bị thu hồi chặn yêu cầu mới và dọn dữ liệu khi ứng dụng phát hiện. Thành viên đã vào Zoom hoặc đã nhận link chịu chính sách Zoom trong phạm vi Spike xác minh. Xử lý chủ trì mất quyền theo D006-03.
- Lỗi tạo/liên kết cuộc họp hoặc mất phản hồi khi lưu. Đối chiếu trạng thái đã biết trước khi retry, tránh tạo phiên hoặc kết quả trùng.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Yêu cầu | Kịch bản |
| --- | --- | --- |
| FR-001 | Bác sĩ đủ quyền chọn đúng bản AI cùng ca, mở bằng chứng, chỉnh nội dung theo nghiệp vụ được duyệt. Giữ bản AI bất biến, phân biệt AI và nội dung bác sĩ. | A1.1 |
| FR-002 | Lưu nháp và xác nhận theo D006-01/02, ghi người, thời điểm và phiên bản nguồn. Chỉ gắn citation có căn cứ. Dữ liệu thiếu hiện “Chưa có dữ liệu”. | A1.1–A1.3 |
| FR-003 | Tra lịch sử và xuất PDF/JSON bản xác nhận theo quyền, giữ provenance và cảnh báo stale. Tái kiểm quyền trước phát tệp. PDF xác nhận nhóm theo bản AI nguồn, đánh dấu nội dung bác sĩ sửa, giữ ghi chú và cảnh báo lịch sử. Tên hiển thị lấy tại thời điểm xuất. Định danh kỹ thuật nằm trong metadata, liên kết bằng chứng giữ trong JSON. | A1.2–A1.4 |
| FR-004 | Tái kiểm quyền, bản đang sửa và nguồn khi lưu/xác nhận. Chặn mất quyền và xung đột, hướng dẫn đọc lại bản hiện hành. | A1.3–A1.4 |
| FR-005 | Quản lý định danh, chủ trì, báo cáo ghim và metadata cuộc họp tối thiểu. Kiểm điều kiện tạo, bắt đầu, tham gia và kết thúc theo D006-03. | A2.1, A2.3, A3.2 |
| FR-006 | Tham gia nhúng trên desktop hỗ trợ, có camera, mic, video và chia sẻ màn hình. Cung cấp Meeting Link đúng quyền khi nhúng không khả dụng. | A2.1–A2.2 |
| FR-007 | Workspace hiển thị hồ sơ, ảnh/ROI, báo cáo AI và bản xác nhận, checklist hiện có, ghi chú và kết quả theo quyền ca. | A2.1, A2.4 |
| FR-008 | Chủ trì lưu ghi chú, lưu kết quả khi kết thúc và truy lịch sử. Trạng thái Zoom hiển thị theo quan sát hoặc “Chưa xác minh”. | A2.4, A3.1–A3.3 |

### Non-functional Requirements và bảo mật

| ID | Yêu cầu | Kịch bản |
| --- | --- | --- |
| NFR-001 | Tái sử dụng D1–D6 và RBAC cho đọc, ghi, xuất, tham gia và fallback. Kiểm tài khoản, phiên, role, membership và liên kết cùng ca. ADMIN không mặc nhiên có quyền lâm sàng. Không dùng lưu trữ công khai. | A1.4, A2.3–A2.4, A3.2 |
| NFR-002 | Dùng HTTPS, giữ secret ở backend. Không log secret, signature, ZAK, link có thông tin xác thực hoặc nội dung lâm sàng. Chỉ gửi metadata họp cần thiết, không tự động gửi PHI. Tắt ghi âm/hình mặc định. Dùng dữ liệu tổng hợp khi demo và Spike, kể cả chia sẻ màn hình. | A2.1–A2.3, S1–S4 |
| NFR-003 | Audit thao tác lưu nháp, xác nhận, xuất, tạo/liên kết, bắt đầu, cấp/từ chối quyền tham gia, lưu kết quả và kết thúc. Giữ audit ở mức metadata. Retry không nhân đôi phiên, bản xác nhận hoặc kết quả. | A1.4, A3.2–A3.3 |
| NFR-004 | Giải phóng kết nối và thiết bị khi rời workspace hoặc đổi ca. Khi phát hiện mất quyền, dọn nội dung cũ, chặn các yêu cầu mới và không cấp link mới. Khả năng vô hiệu quyền đã cấp hoặc ngắt người đã vào Zoom phụ thuộc Spike. | A2.2–A2.4, S3–S4 |

### Key Entities *(include if feature involves data)*

- **Bản AI sơ bộ** — Bản bất biến của 005, gắn ca, bằng chứng và nguồn Mock AI.
- **Bản duyệt bác sĩ** — Nháp hoặc xác nhận, có tác giả, nội dung phân nguồn, bản AI tham chiếu, phiên bản, thời điểm lưu và thông tin xác nhận.
- **Hội chẩn** — Định danh, ca, chủ trì, bản xác nhận ghim, trạng thái nghiệp vụ và thời điểm.
- **Tham chiếu Zoom** — Định danh cuộc họp, liên kết tham gia được bảo vệ, trạng thái quan sát được. Credential tạm thời không thuộc hồ sơ lâm sàng.
- **Kết quả hội chẩn** — Ghi chú/kết quả do bác sĩ nhập, người lưu và thời điểm, gắn với phiên. **Sự kiện audit** lưu dấu thao tác theo NFR-003.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — A1.1–A1.4 lưu đúng từng phiên bản, giữ nguyên 100% bản AI nguồn, truy được tác giả, thời điểm, phiên bản nguồn của từng bản xác nhận.
- **SC-002** — 100% tình huống ma trận quyền nghiệm thu cho kết quả đúng, không trường hợp bị từ chối nào nhận nội dung, tệp, metadata nhạy cảm hoặc quyền tham gia/host mới.
- **SC-003** — Mỗi cấu hình desktop được duyệt đạt đủ camera, mic, video, chia sẻ màn hình và xem dữ liệu cùng ca. Mỗi cấu hình fallback được công bố mở đúng cuộc họp và cho quay lại ca.
- **SC-004** — Mỗi phiên kết thúc hợp lệ có đúng một kết quả trong lịch sử. Các kịch bản đóng tab, rời cuộc họp, thử lại và lỗi không tự đóng phiên hoặc nhân đôi dữ liệu.
- **SC-005** — Giữ nguyên MT3 nghiên cứu. Ít nhất 29/30 kịch bản hoàn thành đúng theo phương pháp đã chốt, báo cáo sẵn sàng p95 ≤60 giây tính từ lúc tải xong tối đa hai trang hồ sơ và một ảnh X-quang, lưu đủ bản AI và bản bác sĩ xác nhận. Mốc p95 kết thúc khi báo cáo sẵn sàng. Ghi riêng bằng chứng nghiệm thu phần mềm, hiệu năng Mock, đánh giá AI thật và đánh giá chuyên gia/lâm sàng.

## Assumptions

- Web + Mock AI dùng dữ liệu tổng hợp. Chuyên gia duyệt quy tắc, nhãn và thuật ngữ chuyên môn. Bác sĩ chịu trách nhiệm nhận định.
- Tái sử dụng checklist chuẩn bị từ 005 ở chế độ xem. Ghi chú và kết quả do bác sĩ nhập.
- Zoom có thể chưa xác minh được trạng thái. Dùng cấu hình phòng và kiểm soát link đã kiểm chứng trong Spike.

## Phạm vi và phụ thuộc

- **Trong phạm vi** — Ca → hồ sơ/X-quang → báo cáo sơ bộ → duyệt/xác nhận → hội chẩn → kết quả/lịch sử. Bố trí vùng họp cạnh dữ liệu ca trên desktop. Tái sử dụng Design System và CaseDetailPage. Bố cục hẹp và lối vào fallback theo Spike.
- **Ngoài phạm vi** — Scheduling, calendar, notification, reminder, thiết kế lại toàn ứng dụng, mục sidebar mới, WebRTC riêng, ghi âm/ghi hình trong ứng dụng, AI phân tích cuộc họp, AI thật và Feature 007–009.
- **Phụ thuộc** — [002](../002-authentication-user-management/spec.md) tài khoản/phiên/RBAC, [003](../003-medical-record/spec.md) ca/hồ sơ/citation và [D1–D6](../003-medical-record/plan.md#resource-authorization-d1d6), [004](../004-xray-management/spec.md) ảnh/Mock/ROI, [005](../005-report-generation/spec.md) báo cáo bất biến/checklist/provenance. Đối chiếu baseline merge và hoàn tất Spike trước khi khóa plan.
- **Bàn giao** — Specify → Plan/Technical Spike → Tasks → Analyze → Backend Implementation → Backend Completion Gate → Frontend → Independent Review → Remediation → Final CI → Acceptance. Chia effort Codex/Antigravity xấp xỉ 5:5, gom batch, chốt contract tại gate. Chạy test theo phạm vi, affected regression sau sửa và full regression tại Required CI/acceptance. Giữ assertions, gắn bằng chứng đúng revision và lấy verdict từ reviewer độc lập.

## Lifecycle và quyền đã duyệt

### Báo cáo bác sĩ

Mỗi DOCTOR đủ quyền có một nháp riêng trên mỗi bản AI. Tác giả sửa và xác nhận nháp của mình. Cùng nháp trên hai phiên kiểm phiên bản trước khi ghi. Xác nhận cạnh tranh trả xung đột cho lượt sau, yêu cầu đọc lại trước khi tiếp tục. Mỗi ca có một bản xác nhận hiện hành. Sửa sau xác nhận tạo bản kế tiếp có truy vết. Khi AI tạo lại hoặc nguồn stale, giữ bản xác nhận cũ trong lịch sử có cảnh báo, yêu cầu duyệt bản hiện hành trước khi mở phiên mới. Hội chẩn đã bắt đầu giữ bản đã ghim.

### Hội chẩn

**PREPARING → IN_PROGRESS → COMPLETED** (Chuẩn bị → Đang hội chẩn → Đã kết thúc). Chủ trì tạo phiên với bản xác nhận hiện hành, liên kết cuộc họp hợp lệ và kiểm điều kiện host trước khi bắt đầu. Cuộc họp Zoom có thể đang chờ host/kết nối trong lúc phiên nghiệp vụ đã mở. Thành viên tham gia sau khi nghiệp vụ mở và theo điều kiện Zoom. Chủ trì kết thúc bằng thao tác lưu kết quả và đóng nghiệp vụ. Mỗi ca có tối đa một phiên chưa kết thúc và có thể tạo phiên mới với ID mới sau khi đóng. Phiên ở trạng thái Chuẩn bị có thể đổi báo cáo ghim sang bản xác nhận mới sau khi kiểm đúng ca và quyền, để xử lý nguồn stale. Sau khi bắt đầu, liên kết bản báo cáo giữ cố định, kể cả khi kết thúc hoặc xác nhận bản mới. Tác động của thao tác đóng lên Zoom chỉ được xác định khi Spike có bằng chứng.

| Vai trò | Báo cáo | Hội chẩn |
| --- | --- | --- |
| DOCTOR phụ trách | Xem, soạn, xác nhận, xuất | Tạo, liên kết, mở với quyền host được kiểm chứng, tham gia, ghi chú/kết quả, kết thúc, xem lịch sử |
| DOCTOR có membership | Xem, soạn, xác nhận, xuất | Tham gia với vai trò thành viên, xem ghi chú/kết quả và lịch sử |
| STAFF có membership | Đọc báo cáo AI/bản xác nhận và bằng chứng theo quyền | Chỉ xem trạng thái và lịch sử cơ bản, không thấy link, metadata nhạy cảm, ghi chú hoặc kết quả |
| ADMIN, người ngoài ca, tài khoản/phiên mất điều kiện | Theo D1–D6 | Từ chối truy cập và cấp quyền mới |

### Quyết định đã duyệt

- **D006-01 A** — DOCTOR phụ trách hoặc DOCTOR member đủ quyền được tạo, sửa và xác nhận nháp của mình. Chặn sửa nháp người khác và mọi ghi của STAFF/ADMIN. Khi xác nhận cạnh tranh, lượt thua đọc lại trạng thái trước khi tiếp tục.
- **D006-02 A** — Lưu nháp. Giữ riêng bản AI và bản bác sĩ đã xác nhận ở trạng thái bất biến, có lịch sử và provenance. Mỗi ca có tối đa một bản xác nhận hiện hành. Khi nguồn stale hoặc AI tạo lại, duyệt lại trước phiên mới. Nội dung bác sĩ bổ sung chỉ có bằng chứng nếu căn cứ được xác minh.
- **D006-03 A** — Bác sĩ phụ trách chủ trì, DOCTOR member hợp lệ tham gia; STAFF chỉ xem trạng thái và lịch sử cơ bản, không được cấp thông tin tham gia. Mỗi ca có một phiên chưa kết thúc, có thể có nhiều phiên hoàn thành. Chủ trì lưu kết quả khi đóng. Nếu chủ trì mất quyền, chặn quyền mới, giữ trạng thái và chờ quyền được khôi phục hợp lệ. Không tự chuyển chủ trì.

## Technical Spike — nội dung chuẩn bị

Zoom Meeting SDK for Web — Component View là phương án chính đã duyệt. Meeting Link là fallback. Zoom mô tả Component View dành cho desktop, khả năng phụ thuộc trình duyệt. Tài liệu phân biệt JWT SDK với các token xác thực người dùng, nêu review ứng dụng và điều kiện xác thực cho cuộc họp ngoài tài khoản. Cần xác minh loại token và ngoại lệ theo ngữ cảnh thực tế. [Web SDK](https://developers.zoom.us/docs/meeting-sdk/web/) · [Component View](https://developers.zoom.us/docs/meeting-sdk/web/component-view/) · [Authorization](https://developers.zoom.us/docs/meeting-sdk/auth/) · [Credentials](https://developers.zoom.us/docs/meeting-sdk/get-credentials/)

**Prerequisites** — Chủ tài khoản/admin hoặc người có quyền Marketplace chuẩn bị meeting, host và participant thử, SDK Client ID/Secret dev qua cấu hình riêng phía backend và origin HTTPS. Ghi loại tài khoản, license, activation/review, phiên bản SDK, trình duyệt. Thử tài khoản ngoài khi được phép. Chỉ xin quyền/credential REST riêng nếu cần tự động quản lý meeting. Dùng ca tổng hợp và danh tính thử.

| ID | PoC tối thiểu sau khi duyệt | Điều kiện đạt |
| --- | --- | --- |
| S1 | Kiểm app Marketplace, quyền SDK, activation, review, license, giới hạn thời lượng/số người và meeting trong/ngoài tài khoản. | Có ma trận điều kiện và bằng chứng host/participant nội bộ. Ghi external là hỗ trợ chỉ khi có bằng chứng phù hợp với điều kiện Zoom. |
| S2 | So sánh liên kết meeting sẵn với tạo qua REST nếu cần, thử host start/join, participant join, ZAK/host authorization và phát JWT SDK. Kiểm OAuth REST riêng, cân nhắc Server-to-Server OAuth nếu phù hợp. | Có một phương án chạy đúng, JWT cấp sau khi kiểm quyền ca, client không tự chọn host. Khi dùng REST, xác minh OAuth đúng quyền cho thao tác quản lý meeting. |
| S3 | Thử React/Vite và ZoomMtgEmbedded, Component View, thiết bị, screen sharing, resize, desktop/mobile, join/leave, đổi ca/unmount và fallback. | Desktop mục tiêu đạt toàn bộ chức năng, giải phóng thiết bị khi rời. Ghi giới hạn mobile/trình duyệt và kiểm link mở đúng meeting trên cấu hình fallback. |
| S4 | Thử HTTPS, người ngoài ca, role host giả, phiên hết hạn, revoke khi họp, reuse link đã cấp, cấu hình phòng, lưu lượng và log. | Không cấp dữ liệu hoặc quyền mới sai quyền, không log secrets/token, không tự gửi PHI. Ghi rõ giới hạn sau khi đã vào Zoom hoặc đã nhận link. |

**Đầu ra** — Prerequisites xác minh được, hướng dẫn cấu hình an toàn, kịch bản PoC với pass/fail và môi trường, giới hạn, kiến trúc khuyến nghị và fallback. Ưu tiên liên kết meeting nếu đạt nghiệp vụ, dùng REST khi chứng minh có nhu cầu. Nếu chức năng desktop chính, host/join, bảo mật hoặc fallback không đạt, ghi blocker và trình phương án trước khi chốt. Xem [Technical Spike](technical-spike.md) để phân biệt tài liệu, thử nghiệm dependency cô lập và các hạng mục live đang chờ kiểm chứng.

## Truy vết yêu cầu

| Nguồn | Yêu cầu | Bằng chứng dự kiến |
| --- | --- | --- |
| PROJECT 005–006, provenance/xác nhận | FR-001–004, NFR-001/003 | A1.1–A1.4, SC-001–002 |
| PROJECT 006, Zoom và workspace | FR-005–007, NFR-002/004 | A2.1–A2.4, SC-002–003, S1–S4 |
| Kết quả nghiệp vụ, lịch sử, audit | FR-005/008, NFR-001/003 | A3.1–A3.3, SC-002/004 |
| Constitution III–V/X, MT3 | FR-001–004/007–008, NFR-001–004 | US1–US3, SC-001–005, S4 |
