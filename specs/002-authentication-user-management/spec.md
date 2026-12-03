# Feature Specification: Authentication & User Management

**Feature Branch**: `codex/update`  
**Created**: 2026-12-03  
**Status**: Clarified  
**Input**: Yêu cầu Feature 002 và lộ trình Authentication First trong PROJECT.md.

## Clarifications

### Session 2026-12-03

- Q: Phiên hết hạn hoặc bị thu hồi khi nào? → A: Idle 30 phút, tối đa 8 giờ, hỗ trợ nhiều thiết bị. Đăng xuất thu hồi phiên hiện tại. Đổi hoặc đặt lại mật khẩu, khóa tài khoản và thay đổi vai trò thu hồi mọi phiên.
- Q: Tài khoản dùng thông tin gì và được cấp mật khẩu thế nào? → A: Email chuẩn hóa và duy nhất, định danh nội bộ bất biến, mật khẩu 8–128 ký tự, chặn mật khẩu phổ biến hoặc dễ đoán. ADMIN cấp hoặc đặt lại mật khẩu tạm thời. Giới hạn 5 lần sai trong 15 phút và chặn 15 phút.
- Q: Vai trò có quyền gì? → A: Mỗi tài khoản có một trong ba vai trò cố định. ADMIN quản lý tài khoản và đọc audit. Backend kiểm tra từng API được bảo vệ, duy trì ADMIN hoạt động cuối cùng và để quyền từng tài nguyên cho Feature 003.
- Q: Ai được bootstrap ADMIN đầu tiên? → A: Người có quyền vận hành Backend, qua cơ chế riêng không công khai. Không dùng thông tin mặc định và không tạo thêm ADMIN khi đã có ADMIN.
- Q: Audit ghi gì và được quản lý thế nào? → A: Giữ 90 ngày trong prototype, ghi actor và target khi xác định được, action, timestamp và outcome. ADMIN được đọc. API nghiệp vụ không cho sửa hoặc xóa và bản ghi không chứa thông tin xác thực nhạy cảm.

## User Scenarios & Testing *(mandatory)*

### US1 — Đăng nhập, duy trì và kết thúc phiên (P1)

Người dùng nội bộ cần vào hệ thống bằng tài khoản cá nhân và kết thúc phiên khi rời hệ thống. Đây là điều kiện để truy cập mọi chức năng được bảo vệ. **Kiểm thử độc lập** bằng tài khoản tổng hợp và đồng hồ kiểm thử.

| ID | Cho trước | Khi | Kết quả |
| --- | --- | --- | --- |
| A1.1 | Tài khoản hoạt động đã đổi mật khẩu tạm thời | Đăng nhập bằng email hợp lệ có biến thể hoa thường hoặc khoảng trắng đầu cuối và mật khẩu đúng, sau đó tải lại và xem tài khoản | Đăng nhập cùng tài khoản và hiển thị đúng email, tên hiển thị và vai trò |
| A1.2 | Có email chưa đăng ký, email thuộc tài khoản khóa và tài khoản hoạt động | Thử từng trường hợp đăng nhập thất bại | Cùng mã phản hồi và thông báo chung, không cấp phiên hoặc tiết lộ tình trạng tài khoản |
| A1.3 | Cùng email và nguồn thử đã sai bốn lần trong 15 phút | Thử sai lần thứ năm, thử thông tin đúng trước và đúng mốc hết chặn | Lần thứ năm thất bại, lần đúng trước mốc bị chặn, lần đúng tại mốc được phép nếu tài khoản hoạt động |
| A1.4 | Phiên đang hợp lệ | Thử truy cập và làm mới ngay trước và đúng hai mốc hết hạn trong các lượt độc lập, kể cả refresh tự động | Backend chặn cả truy cập và làm mới tại mỗi mốc. Refresh tự động không dời mốc idle hoặc tuyệt đối |
| A1.5 | Cùng người dùng có hai phiên độc lập | Đăng xuất một phiên, gửi lại yêu cầu bằng phiên đã đăng xuất | Phiên đó bị thu hồi và không làm mới được; phiên kia vẫn hoạt động. |
| A1.6 | Yêu cầu thay đổi trạng thái được khởi phát ngoài ngữ cảnh sử dụng hợp lệ | Gửi yêu cầu cùng quyền đăng nhập của người dùng | Yêu cầu bị từ chối và trạng thái không đổi. |
| A1.7 | Có lịch sử sai từ một nguồn | Thử biến thể email, lần sai cũ ngoài cửa sổ, đăng nhập đúng trước ngưỡng và thử dồn dập trong thời gian chặn | Biến thể email dùng chung bộ đếm. Lần cũ hết hiệu lực, đăng nhập thành công xóa bộ đếm của cặp, thử khi bị chặn không gia hạn. Một nguồn khác vẫn đăng nhập được bằng thông tin đúng nếu không chạm giới hạn của nguồn đó |
| A1.8 | Một nguồn gửi yêu cầu lần lượt trên nhiều email | Thử gồm cả email có và không có tài khoản | Giới hạn bổ sung theo nguồn áp dụng vượt ngưỡng của nguồn, với phản hồi độc lập việc email có tồn tại |

### US2 — Khởi tạo và quản trị tài khoản nội bộ (P1)

Người vận hành cần thiết lập ADMIN đầu tiên để đội ngũ có thể cấp tài khoản và quản trị quyền. **Kiểm thử độc lập** bằng môi trường trống và bộ tài khoản tổng hợp.

| ID | Cho trước | Khi | Kết quả |
| --- | --- | --- | --- |
| A2.1 | Môi trường chưa có ADMIN hoặc đã có ADMIN | Thử qua bề mặt công khai, thử bằng tác nhân thiếu quyền vận hành và chạy đồng thời hai lượt được phép trong môi trường trống | Không có public bootstrap endpoint. Chỉ một lượt được phép tạo ADMIN. Khi đã có ADMIN, bootstrap không tạo hoặc sửa tài khoản |
| A2.2 | ADMIN có phiên đầy đủ | Tạo tài khoản, mở danh sách và chi tiết, sửa tên hiển thị | Thấy email chuẩn hóa, vai trò, trạng thái và thông tin hiển thị đúng. Phản hồi không chứa mật khẩu, password hash hoặc thông tin xác thực phiên |
| A2.3 | Có email đã tồn tại, kể cả tài khoản khóa | Thử tạo trùng chính xác, trùng sau lowercase hoặc trim và tạo đồng thời cùng email chuẩn hóa | Báo trùng cho ADMIN và chỉ có một tài khoản trên mỗi email chuẩn hóa |
| A2.4 | Tài khoản đang có phiên | ADMIN khóa, sau đó mở khóa | Khi còn khóa, đăng nhập bị từ chối. Mọi phiên cũ bị từ chối khi khóa và cả sau mở khóa, kể cả làm mới. Mở khóa cho phép đăng nhập mới. |
| A2.5 | Tài khoản đang có phiên | ADMIN đổi sang vai trò hợp lệ khác | Mọi phiên cũ mất hiệu lực; phiên đăng nhập mới nhận đúng vai trò mới. |
| A2.6 | Hệ thống có một hoặc hai ADMIN hoạt động | Thử khóa hoặc hạ vai trò ADMIN cuối cùng, kể cả hai thao tác đồng thời | Sau mỗi thay đổi thành công còn ít nhất một ADMIN hoạt động; thao tác vi phạm bị từ chối. |
| A2.7 | ADMIN có phiên đầy đủ | Thử tạo với email trống hoặc sai định dạng, thử sửa email và thử xóa cứng | Không tạo, sửa email hoặc xóa tài khoản trong các lượt tương ứng |

### US3 — Truy cập và điều hướng theo vai trò (P1)

Mỗi thành viên cần thấy chức năng mình được phép dùng. Việc kiểm tra tại Backend bảo vệ hệ thống cả khi người dùng mở liên kết trực tiếp hoặc tự gửi yêu cầu. **Kiểm thử độc lập** bằng phiên tổng hợp của từng vai trò và yêu cầu không có phiên.

| ID | Cho trước | Khi | Kết quả |
| --- | --- | --- | --- |
| A3.1 | Không có phiên, hoặc phiên hết hạn/thu hồi | Mở trang được bảo vệ và gọi trực tiếp chức năng tương ứng | Backend yêu cầu xác thực; giao diện đưa về đăng nhập và ngừng hiển thị dữ liệu được bảo vệ. |
| A3.2 | Phiên DOCTOR hoặc STAFF hợp lệ | Mở đường dẫn quản trị, gọi trực tiếp từng thao tác ADMIN, thử đổi vai trò qua thao tác cá nhân | Giao diện báo thiếu quyền; Backend từ chối, không trả dữ liệu quản trị hoặc thay đổi trạng thái. Kiểm thử gồm đọc audit và đặt lại mật khẩu. |
| A3.3 | Phiên hợp lệ của từng vai trò | Đăng nhập và mở điều hướng | Cả ba vai trò thấy chức năng tài khoản cá nhân; chỉ ADMIN thấy chức năng quản trị. |

### US4 — Đổi mật khẩu và khôi phục quyền truy cập nội bộ (P2)

Người dùng tự đổi mật khẩu hoặc nhờ ADMIN đặt lại qua quy trình nội bộ. **Kiểm thử độc lập** bằng ADMIN, tài khoản mới và tài khoản tổng hợp có hai phiên.

| ID | Cho trước | Khi | Kết quả |
| --- | --- | --- | --- |
| A4.1 | Phiên hợp lệ và mật khẩu hiện tại đúng | Đổi sang mật khẩu đáp ứng chính sách | Tất cả phiên, gồm phiên thực hiện, bị thu hồi; mật khẩu cũ bị từ chối và mật khẩu mới đăng nhập được. |
| A4.2 | Phiên hợp lệ | Nhập sai mật khẩu hiện tại hoặc mật khẩu mới không đạt chính sách | Hiển thị lỗi phù hợp; mật khẩu và trạng thái phiên không đổi. |
| A4.3 | Tài khoản vừa được cấp hoặc đặt lại mật khẩu tạm thời | Đăng nhập, gọi trực tiếp thao tác được bảo vệ và đổi mật khẩu | Phiên chỉ được đổi mật khẩu, làm mới trong giới hạn phiên hoặc đăng xuất. Sau khi đổi, tất cả phiên bị thu hồi. Đăng nhập với mật khẩu mới khôi phục các quyền theo vai trò |
| A4.4 | Tài khoản có hai phiên đang hoạt động | ADMIN đặt lại mật khẩu, sau đó thử cả hai phiên và thông tin đăng nhập cũ | Mọi phiên cũ bị thu hồi ngay khi đặt lại thành công và mật khẩu cũ không đăng nhập được. Mật khẩu tạm thời mới chỉ cấp phiên giới hạn |
| A4.5 | Có bộ mật khẩu thử kiểm soát độ dài và độ phổ biến | Thử 7, 8, 128, 129 ký tự, mật khẩu phổ biến hoặc dễ đoán, mật khẩu có khoảng trắng đầu cuối tại luồng cấp, đặt lại và đổi mật khẩu | Bộ mẫu phù hợp 8 và 128 ký tự được chấp nhận. Mẫu 7, 129, phổ biến hoặc dễ đoán bị từ chối. Mật khẩu được kiểm chứng đúng chuỗi nhập, kể cả khoảng trắng, và không bị cắt ngắn |
| A4.6 | Hai lượt đổi hoặc đặt lại cạnh tranh trên cùng tài khoản | Cho hai lượt chạy đồng thời rồi thử lại mật khẩu và các phiên có trước lần thay đổi thành công cuối cùng | Chỉ mật khẩu của thay đổi thành công cuối cùng còn hiệu lực. Phiên có trước lần thay đổi đó không được dùng lại |

### US5 — Truy vết sự kiện bảo mật (P2)

ADMIN cần đọc sự kiện bảo mật để truy vết thao tác. **Kiểm thử độc lập** bằng sự kiện tổng hợp, ba vai trò và đồng hồ kiểm thử.

| ID | Cho trước | Khi | Kết quả |
| --- | --- | --- | --- |
| A5.1 | Có bộ sự kiện FR-014 | Thực hiện từng sự kiện, đọc audit bằng ADMIN và thử đọc bằng DOCTOR hoặc STAFF | ADMIN đọc được bản ghi với đúng trường và không có dữ liệu bị cấm. DOCTOR và STAFF bị từ chối |
| A5.2 | Hệ thống không thể bảo đảm lưu audit cho thay đổi bảo mật | Thử bootstrap, tạo/sửa tài khoản, khóa/mở khóa, đổi vai trò, đổi hoặc đặt lại mật khẩu | Không báo thành công hoặc áp dụng thay đổi thiếu audit; thu hồi phiên khi đăng xuất vẫn được ưu tiên và lỗi audit được báo cho vận hành. |
| A5.3 | Có bản ghi ngay trước và tại mốc đủ 90 ngày | Kiểm tra khả năng đọc ở hai mốc và thử sửa hoặc xóa qua API nghiệp vụ với mọi vai trò | Bản ghi còn trong hạn có thể đọc theo quyền. Bản ghi đủ 90 ngày không còn truy xuất được qua API audit. Mọi yêu cầu sửa hoặc xóa qua API nghiệp vụ bị từ chối |

### Edge Cases

- Email trống sau khi trim hoặc sai định dạng, vai trò ngoài danh sách hoặc dữ liệu cập nhật không hợp lệ bị từ chối mà không thay đổi tài khoản.
- Tạo trùng và cập nhật song song phải giữ tính duy nhất và điều kiện còn ADMIN hoạt động, kể cả khi cùng một người tự hạ quyền.
- Khi làm mới phiên cạnh tranh với khóa tài khoản, đổi vai trò, đổi hoặc đặt lại mật khẩu hoặc đăng xuất, yêu cầu bắt đầu sau khi thay đổi có hiệu lực phải bị từ chối với phiên cũ.
- Hai lượt làm mới gần nhau từ cùng phiên không được kéo dài quá hạn tuyệt đối hoặc phục hồi phiên đã mất hiệu lực.
- Lượt đăng xuất lặp lại sau khi phiên đã mất hiệu lực dẫn về trạng thái đăng nhập; không tạo phiên hoặc khôi phục quyền cũ.
- Khi không xác định được trạng thái phiên hoặc quyền hiện tại, Backend từ chối truy cập chức năng được bảo vệ.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Yêu cầu | Nghiệm thu |
| --- | --- | --- |
| FR-001 | Dùng email và mật khẩu để đăng nhập, với đúng một vai trò ADMIN, DOCTOR hoặc STAFF trên mỗi tài khoản. Chỉ tài khoản hoạt động và có thông tin đúng mới được cấp phiên. Phạm vi không có Username, xác minh email qua OTP, đăng ký công khai hoặc Shared Demo Token. | A1.1–A1.2, A2.5, A4.3 |
| FR-002 | Đếm thất bại trong cửa sổ trượt 15 phút theo cặp email đã chuẩn hóa và nguồn yêu cầu. Lần sai thứ năm kích hoạt chặn cặp đó 15 phút tính từ lần sai, không khóa toàn tài khoản. Lượt đang bị chặn không gia hạn. Thành công đặt lại bộ đếm của cặp, và khi hết chặn bắt đầu đếm lại. Có giới hạn bổ sung theo nguồn trên nhiều email. Dùng cùng mã phản hồi và thông báo với email chưa đăng ký, mật khẩu sai và tài khoản khóa trong cùng trạng thái giới hạn, không để khác biệt xử lý tiết lộ việc email tồn tại. | A1.2–A1.3, A1.7–A1.8 |
| FR-003 | Backend áp dụng giới hạn 30 phút không có thao tác được bảo vệ thành công do người dùng khởi phát hoặc 8 giờ kể từ lúc đăng nhập, tùy mốc đến trước. Refresh tự động không đặt lại hai mốc. Phiên hết hạn hoặc bị thu hồi không được truy cập hoặc làm mới. Hỗ trợ nhiều phiên độc lập trên nhiều thiết bị. | A1.1, A1.4–A1.5 |
| FR-004 | Đăng xuất thu hồi phiên hiện tại và chặn mọi yêu cầu truy cập hoặc làm mới tiếp theo bằng phiên đó. Các phiên độc lập khác tiếp tục theo chính sách riêng. | A1.5, A3.1 |
| FR-005 | Mỗi người dùng đã xác thực được xem email, tên hiển thị, vai trò và trạng thái tài khoản của mình. | A1.1, A3.3 |
| FR-006 | Đổi mật khẩu cá nhân yêu cầu xác minh mật khẩu hiện tại và kiểm tra mật khẩu mới theo chính sách. Sau khi đổi thành công, thu hồi mọi phiên của tài khoản và yêu cầu đăng nhập lại. Lượt thất bại không đổi mật khẩu hoặc thu hồi phiên. | A4.1–A4.2 |
| FR-007 | ADMIN được tạo tài khoản với email, tên hiển thị, một vai trò hợp lệ và mật khẩu ban đầu tạm thời đạt chính sách. ADMIN được xem danh sách và chi tiết, sửa tên hiển thị và vai trò. Không hỗ trợ xóa cứng. | A2.2–A2.7, A4.3 |
| FR-008 | Chuẩn hóa email bằng trim và lowercase trước kiểm tra định dạng và tính duy nhất. Email duy nhất cả với tài khoản khóa và không thay đổi trong MVP. Tài khoản có định danh nội bộ bất biến, độc lập với email và dùng định danh đó làm khóa chính. | A1.1, A2.3, A2.7, SC-004 |
| FR-009 | ADMIN được khóa và mở khóa tài khoản. Khóa hoặc đổi vai trò thu hồi toàn bộ phiên của tài khoản tại thời điểm thay đổi thành công. Mở khóa không khôi phục phiên cũ. | A2.4–A2.5 |
| FR-010 | Sau bootstrap, ngăn mọi thao tác khóa hoặc đổi vai trò làm hệ thống mất ADMIN đang hoạt động cuối cùng, kể cả khi cập nhật đồng thời. | A2.6 |
| FR-011 | Backend xác thực phiên, kiểm tra trạng thái tài khoản và thực thi quyền theo ma trận trên mọi chức năng được bảo vệ. Phân biệt trường hợp cần xác thực lại với trường hợp phiên hợp lệ nhưng thiếu quyền. Từ chối theo mặc định nếu chức năng chưa có quyền cho phép rõ ràng hoặc không xác định được quyền. | A2.4–A2.5, A3.1–A3.2 |
| FR-012 | Frontend bảo vệ các trang cá nhân và quản trị, xử lý truy cập trực tiếp và điều hướng theo vai trò. Khi phiên hết hiệu lực hoặc quyền bị từ chối, ngừng hiển thị nội dung được bảo vệ tương ứng. | A3.1–A3.3 |
| FR-013 | Mật khẩu chỉ được lưu dưới dạng kiểm chứng không thể đảo ngược. Không nhúng tài khoản mặc định, mật khẩu hay secret trong mã hoặc tài liệu; không đưa token vào URL hoặc log. Bảo vệ thông tin xác thực khi truyền và từ chối yêu cầu thay đổi trạng thái khởi phát ngoài ngữ cảnh sử dụng hợp lệ. | A1.6, A2.2, A5.1; rà mã, cấu hình và dữ liệu kiểm thử theo SC-005 |
| FR-014 | Audit kết quả xác thực, giới hạn đăng nhập, đăng xuất, thu hồi phiên, bootstrap, quản trị tài khoản gồm đổi hoặc đặt lại mật khẩu và thay đổi quyền, cùng truy cập bị từ chối. Ghi actor và target khi xác định được, action, timestamp và outcome. ADMIN được đọc. Giữ 90 ngày trong prototype và không cung cấp thao tác sửa hoặc xóa qua API nghiệp vụ. Không ghi mật khẩu, password hash, token, secret hoặc nội dung bệnh án. | A5.1–A5.3 |
| FR-015 | Chỉ người có quyền vận hành Backend được bootstrap ADMIN đầu tiên. Không có public bootstrap endpoint hoặc email và mật khẩu mặc định hardcode. Khi đã có ADMIN, kể cả trạng thái khóa, bootstrap không tạo thêm ADMIN. Hai lượt chạy đồng thời chỉ tạo tối đa một ADMIN. | A2.1, SC-005 |
| FR-016 | Cung cấp cơ chế Backend dùng chung để module sau xác định danh tính và kiểm tra quyền theo vai trò. Quyền đối với ca và PDF do Feature 003 đặc tả riêng; quyền ADMIN tự thân không cấp quyền đọc bệnh án. | A3.2; rà ranh giới ở SC-006 |
| FR-017 | ADMIN được đặt lại mật khẩu cho tài khoản bằng mật khẩu tạm thời đạt chính sách và thu hồi mọi phiên của tài khoản khi thành công. Mật khẩu khi cấp (gồm bootstrap) hoặc đặt lại phải được đổi trước mọi chức năng được bảo vệ ngoài đổi mật khẩu, làm mới phiên giới hạn và đăng xuất. Backend thực thi giới hạn trên từng yêu cầu. Frontend chuyển người dùng vào luồng đổi mật khẩu. Lần đổi từ mật khẩu tạm thời yêu cầu xác minh mật khẩu hiện tại và đăng nhập lại sau khi đổi. | A4.3–A4.4, A4.6 |
| FR-018 | Khi cấp, đặt lại hoặc đổi mật khẩu, chỉ chấp nhận chuỗi từ 8 đến 128 ký tự và từ chối mật khẩu phổ biến hoặc dễ đoán. Giữ nguyên chuỗi nhập khi kiểm chứng, gồm khoảng trắng đầu cuối. Không cắt ngắn. | A4.2, A4.5 |

### Ma trận quyền

Đăng nhập yêu cầu tài khoản hoạt động và thông tin xác thực hợp lệ. Các thao tác sau đăng nhập yêu cầu phiên hợp lệ và tài khoản hoạt động. Bootstrap dành riêng cho người có quyền vận hành Backend. Với mật khẩu tạm thời, mọi vai trò chỉ có quyền đổi mật khẩu, làm mới phiên giới hạn và đăng xuất.

| Hành động | ADMIN | DOCTOR | STAFF |
| --- | --- | --- | --- |
| Đăng nhập bằng thông tin cá nhân | Có | Có | Có |
| Duy trì, làm mới, đăng xuất phiên của mình | Có | Có | Có |
| Xem tài khoản và đổi mật khẩu của mình | Có | Có | Có |
| Tạo, liệt kê và xem chi tiết tài khoản | Có | Không | Không |
| Sửa tên hiển thị, đổi vai trò, khóa hoặc mở khóa | Có, theo FR-010 | Không | Không |
| Đặt lại mật khẩu tài khoản | Có | Không | Không |
| Đọc audit | Có | Không | Không |
| Sửa hoặc xóa audit qua API nghiệp vụ | Không | Không | Không |
| Xóa cứng tài khoản | Không | Không | Không |
| Truy cập ca hoặc PDF theo vai trò ứng dụng | Chưa cấp ở 002 | Chưa cấp ở 002 | Chưa cấp ở 002 |

### Key Entities

- **Tài khoản** gồm định danh nội bộ bất biến, email chuẩn hóa duy nhất, tên hiển thị, thông tin kiểm chứng mật khẩu, trạng thái phải đổi mật khẩu, vai trò và trạng thái hoạt động hoặc khóa.
- **Vai trò** xác định nhóm quyền hệ thống của ADMIN, DOCTOR hoặc STAFF.
- **Phiên** gắn với một tài khoản, có thời điểm bắt đầu, hoạt động gần nhất, giới hạn hiệu lực và trạng thái thu hồi.
- **Trạng thái giới hạn đăng nhập** theo dõi số lần thất bại và thời gian chờ theo cặp email chuẩn hóa và nguồn, cùng giới hạn bổ sung theo nguồn.
- **Sự kiện audit** ghi thời điểm, hành động, tác nhân, đối tượng, kết quả và lý do ở mức cần thiết để truy vết.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** — 3/3 vai trò với mật khẩu đã đổi sau khi cấp hoàn thành luồng đăng nhập, tải lại, xem tài khoản, làm mới và đăng xuất trên tài khoản tổng hợp.
- **SC-002** — 100% lượt kiểm thử gọi trực tiếp với phiên thiếu, hết hạn, bị thu hồi hoặc sai quyền bị từ chối; không trả dữ liệu được bảo vệ hoặc ghi thay đổi trái quyền. Kiểm thử mọi thao tác quản trị với cả DOCTOR và STAFF.
- **SC-003** — 100% lượt thử chính sách phiên và đăng nhập đạt kết quả đã đặc tả ngay trước và tại mỗi mốc thời gian, và trước và khi chạm ngưỡng số lần sai; kiểm tra ít nhất hai phiên độc lập cho từng sự kiện đăng xuất, khóa, đổi vai trò, đổi mật khẩu và đặt lại mật khẩu.
- **SC-004** — Trong ít nhất 10 lượt kiểm thử cho mỗi tình huống cạnh tranh bootstrap, tạo trùng và khóa/hạ quyền ADMIN cuối, không phát sinh bootstrap lặp, email chuẩn hóa trùng hoặc trạng thái mất toàn bộ ADMIN hoạt động.
- **SC-005** — 100% loại sự kiện FR-014 có bằng chứng audit; 0 giá trị kiểm thử đại diện cho mật khẩu, password hash, token, secret hoặc nội dung bệnh án trong log và 0 token trong URL của các luồng thử. Rà cấu hình, mã và dữ liệu thử để xác nhận không có tài khoản xác thực hardcode hoặc mật khẩu lưu dạng rõ.
- **SC-006** — 100% ô trong ma trận được đối chiếu bằng kiểm thử quyền hoặc rà phạm vi. Rà phạm vi ghi nhận 0 bảng ca, API hồ sơ hoặc quyền đọc bệnh án mới từ 002.
- **SC-007** — Một người kiểm thử cho mỗi vai trò, dùng tài khoản tổng hợp, hoàn tất đăng nhập và tìm trang tài khoản trong tối đa 1 phút mỗi người. Người kiểm thử ADMIN hoàn tất tạo và tìm tài khoản vừa tạo trong tối đa 3 phút. Bắt đầu đo khi hiển thị màn hình tương ứng và đã có dữ liệu nhập.

- **SC-008** — 100% tình huống A2.3, A2.7 và A4.3–A4.6 đạt kết quả mong đợi, bao gồm bốn mốc độ dài, chuỗi có khoảng trắng, các thao tác với mật khẩu tạm thời và cạnh tranh đổi hoặc đặt lại.
- **SC-009** — 100% tình huống A5.1 và A5.3 đạt kết quả mong đợi cho quyền đọc theo vai trò, giới hạn lưu 90 ngày và từ chối mọi yêu cầu sửa hoặc xóa qua API nghiệp vụ.

## Assumptions

- ADMIN cấp mật khẩu tạm thời qua kênh nội bộ bảo mật. Người vận hành Backend dùng quy trình cấp thông tin bootstrap được ủy quyền. Plan xác định cách nhận diện nguồn đáng tin cậy, ngưỡng bổ sung theo nguồn và tập tiêu chí kiểm thử mật khẩu phổ biến hoặc dễ đoán.
- Foundation 001 cung cấp nền tảng Web, readiness, cấu hình môi trường, migration và CI. Kiểm thử hồi quy contract readiness khi tích hợp. Dùng dữ liệu tổng hợp để nghiệm thu 002.
- Backend First theo thứ tự Codex Backend → Independent Review → User-approved Merge → Antigravity Frontend → Independent Review → User-approved Merge → Integration → CI → Acceptance. Hai bên thống nhất contract trước khi tích hợp.

### Ranh giới phạm vi

- Feature 003 phụ trách quyền từng ca, phân công bác sĩ, quyền đọc PDF, case assignments, bảng ca và API hồ sơ.
- Ngoài 002 gồm PATIENT, cổng bệnh nhân, đăng ký công khai, OAuth/Social Login, email password recovery, MFA/OTP, Medical Record, X-quang, báo cáo, Zoom, AI thật, đánh giá MT1–MT3 và IAM enterprise.
- Các tiêu chí SC của 002 đo nghiệm thu tính năng. MT1–MT3 và KPI nghiên cứu áp dụng theo PROJECT.md. Công nghệ phiên, lưu trữ mật khẩu, schema và API chi tiết thuộc Plan.
