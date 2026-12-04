# Implementation Plan — Authentication & User Management

**Branch**: `codex/update` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md) | **Status**: Đã duyệt thiết kế  
**Input**: Feature 002 đã Clarify với 5 User Stories, 27 Acceptance Scenarios, 18 FR và 9 SC.

## Summary

Mở rộng Modular Monolith Foundation bằng định danh cá nhân, phiên có thể thu hồi, quản trị tài khoản, RBAC và audit. PostgreSQL giữ trạng thái có thẩm quyền. Frontend dùng cùng origin qua đường dẫn tương đối `/api` và tuân theo [OpenAPI](contracts/authentication.openapi.json). Thiết kế dành cho prototype với dữ liệu tổng hợp.

## Technical Context

| Hạng mục | Lựa chọn |
| --- | --- |
| Runtime hiện có | Python 3.12.16 (uv 0.13.6 trong CI), Node.js 22.17.1, npm 10.9.2 và PostgreSQL 17.9. FastAPI 0.128.x, Pydantic 2.x, SQLAlchemy 2.0.x, Alembic 1.18.x, psycopg 3.3.x, React 19.2 và TypeScript 5.9. |
| Dependency bổ sung khi Implement | `pydantic[email]`, `pwdlib[argon2]`, PyJWT và React Router 7.18.7. Dùng FastAPI Security HTTPBearer cho JWT. React Context có sẵn. Xem đánh giá tương thích, giấy phép và lựa chọn phiên bản ở [research.md](research.md). |
| Lưu trữ | PostgreSQL 17 theo CI hiện có. Bổ sung migration tiếp nối `0001_foundation`. |
| Kiểm thử | Ruff, pytest với PostgreSQL thật, ESLint, Prettier, TypeScript, Vitest, Playwright Chromium và GitHub Actions PR hiện có. |
| Môi trường | Loopback với Vite proxy trong dev. HTTPS cùng origin tại môi trường phục vụ. Proxy tin cậy cấu hình theo mạng triển khai thực tế. |
| Mục tiêu | Ngưỡng thao tác người dùng SC-007 và các ngưỡng phiên/giới hạn đã duyệt. Thu chi phí Argon2id và thời gian chờ khóa DB trong kiểm thử đồng thời. |
| Phạm vi | Ba vai trò, một ứng dụng Backend/Frontend, một PostgreSQL và không thêm Redis. |

## Constitution Check

| Phạm vi nguyên tắc | Trước thiết kế | Sau thiết kế |
| --- | --- | --- |
| I–IV và X | Đủ điều kiện lập Plan cho 002. MT1–MT3 và phạm vi y tế theo PROJECT. | Thiết kế chỉ sử dụng dữ liệu tổng hợp và giới hạn công việc ở tài khoản, phiên, audit và cơ chế kiểm tra vai trò dùng chung. Quyền từng ca và PDF thuộc 003. |
| V | Cần bảo vệ thông tin xác thực và giữ đúng quyền. | Secret từ cấu hình an toàn, audit và lỗi dùng dữ liệu cho phép, API nhạy cảm no-store. Ma trận yêu cầu kiểm chứng bằng dữ liệu tổng hợp và kiểm thử trực tiếp Backend. |
| VI–VIII | Spec đã Clarify. Foundation là phụ thuộc trực tiếp. | Đã mô tả hợp đồng và traceability. Người dùng đã duyệt Plan và quyết định kỹ thuật cập nhật. Codex và Antigravity thống nhất contract trước tích hợp. |
| IX | Tái sử dụng Modular Monolith và PostgreSQL. | Chọn phiên có trạng thái vì yêu cầu thu hồi tức thời và dùng chung cơ chế transaction PostgreSQL. Refresh dùng opaque token với hash lưu trong PostgreSQL, theo PROJECT đã cập nhật. |

## Project Structure

### Documentation

- [Spec](spec.md), [nghiên cứu](research.md), [mô hình dữ liệu](data-model.md), [OpenAPI](contracts/authentication.openapi.json) và [quickstart](quickstart.md).
- Thư mục Feature 002 giữ tài liệu thiết kế và bằng chứng rà soát. Backlog triển khai nằm trong [tasks.md](tasks.md).

### Source Code

| Vị trí dự kiến | Trách nhiệm |
| --- | --- |
| `backend/app/modules/authentication/` | Login, refresh, logout, mật khẩu, phiên, thao tác bootstrap qua CLI. |
| `backend/app/modules/users/` | Tạo/liệt kê/chi tiết/cập nhật tài khoản, trạng thái, vai trò, orchestration cho reset và điều kiện ADMIN cuối. |
| `backend/app/modules/authorization/` | FastAPI dependencies xác thực principal, từ chối mặc định, guard phiên đầy đủ hoặc giới hạn và bộ kiểm tra vai trò dùng lại cho module sau. |
| `backend/app/modules/audit/` | Ghi sự kiện có cấu trúc, truy vấn ADMIN và CLI cleanup. Caller quản lý transaction cho thay đổi bắt buộc có audit. |
| `backend/app/main.py`, `backend/app/core/`, `backend/migrations/`, `backend/tests/` | Mở rộng entrypoint/lifespan hiện có, cấu hình xác thực, migration và test. Readiness tiếp tục hoạt động theo contract Foundation. |
| `frontend/src/features/authentication/`, `frontend/src/features/users/`, `frontend/src/features/audit/`, `frontend/src/App.tsx`, `frontend/e2e/` | Auth Context, API client và guards dùng chung, trang tài khoản/quản trị và kiểm thử tích hợp. |

Users sở hữu lifecycle của tài khoản. Authentication sở hữu lifecycle thông tin xác thực và phiên. Authorization kết hợp trạng thái hiện tại với quyền của từng operation. Audit nhận actor/target/action/outcome có cấu trúc, tránh dependency ngược sang router hoặc giao diện. Dùng một transaction nghiệp vụ cho trạng thái người dùng, thu hồi phiên và audit thành công tương ứng.

## Thiết kế Backend

### Xác thực, phiên và truy cập

- Login nhận JSON email/password. Email dùng trim/lowercase và EmailStr; kiểm tra chính sách mật khẩu ở cấp, đổi, đặt lại và bootstrap. Giữ nguyên chuỗi mật khẩu để kiểm chứng. Chặn mật khẩu phổ biến/dễ đoán hoàn toàn cục bộ theo [research.md](research.md).
- PyJWT ký access token HS256 với khóa riêng, thời hạn tối đa 15 phút và cắt tại absolute timeout. Access JWT được kiểm tra chữ ký, thuật toán cố định, claims bắt buộc, type, issuer, audience và liên kết user/session; quyền lấy từ DB. Refresh dùng chuỗi opaque ngẫu nhiên từ CSPRNG, chỉ lưu hash phía server và tra phiên bằng hash. Client chỉ quản lý Bearer access token trong bộ nhớ, xử lý refresh qua cookie. Không đưa token vào URL hoặc log.
- Mỗi API được bảo vệ kiểm tra phiên, thời hạn, trạng thái tài khoản, yêu cầu đổi mật khẩu và quyền thao tác. Khởi tạo idle từ login. `X-User-Activity: 1` chỉ được Frontend gửi cho thao tác do người dùng khởi phát. Backend chỉ dời idle sau xử lý thành công trên endpoint Bearer được bảo vệ; đây là tín hiệu hoạt động, không cấp quyền. Reload, tự gọi hồ sơ, polling và refresh không dời idle. Tại đúng mốc idle 30 phút hoặc absolute 8 giờ, từ chối truy cập và refresh. Backend lấy thời gian UTC có thể kiểm soát trong test.
- Refresh kiểm tra trạng thái và xoay token trong transaction; chỉ phát credential sau commit. Token đã xoay mà còn trong thời gian hiệu lực và khớp digest được xem là reuse, thu hồi cả phiên liên quan. Token sai hoặc không tìm thấy bị từ chối mà không cho phép tác nhân ngoài thu hồi phiên tùy ý. Tất cả API kiểm tra DB nên access token cũ mất hiệu lực ngay sau commit thu hồi.
- Logout thu hồi phiên hiện tại, kể cả khi access hết hạn mà vẫn xác định được phiên bằng refresh hợp lệ. Lặp lại khi phiên đã mất hiệu lực trả kết quả idempotent theo contract. Nếu DB không xác nhận được thu hồi, trả 503; UI xóa trạng thái xác thực trong bộ nhớ và báo người dùng cần thử lại để xác nhận đăng xuất.
- Đổi mật khẩu tự phục vụ xác minh mật khẩu hiện tại. Reset bởi ADMIN cấp mật khẩu tạm thời. Đổi, reset, khóa hoặc đổi vai trò thu hồi toàn bộ phiên trong transaction; mở khóa không khôi phục phiên. Mật khẩu ban đầu và reset chỉ cấp phiên đổi mật khẩu, refresh và logout. Sau đổi thành công, đăng nhập lại. Reset tài khoản ADMIN vẫn để tài khoản đó ở vai trò ADMIN và trạng thái hoạt động, với luồng đổi mật khẩu khả dụng.
- Browser mutations yêu cầu exact Origin đã cấu hình và `X-CSRF-Protection: 1`, kể cả login/refresh/logout. Dùng refresh cookie host-only, HttpOnly, SameSite=Strict, path giới hạn theo contract và Secure trên HTTPS. Dev chỉ cho ngoại lệ HTTP loopback có cấu hình tường minh. Không mở CORS cross-origin ở prototype. Tất cả phản hồi Feature 002 dùng `Cache-Control: no-store`; lỗi chuẩn hóa và loại bỏ input nhạy cảm khỏi response.

### Rate limiting và trách nhiệm vận hành

- Nguồn lấy từ IP peer trực tiếp. Chỉ tin một giá trị IP trong `X-Forwarded-For` do proxy peer nằm trong allowlist ghi đè sau khi loại header từ client. Header thiếu hoặc không hợp lệ từ proxy tin cậy dùng nguồn peer dự phòng có giới hạn chung và cảnh báo đã lọc. Tắt xử lý forwarding tự động tại Uvicorn khi lớp ứng dụng cần kiểm tra peer socket và header gốc, để tránh diễn giải hai lần. Không tin wildcard, chuỗi forwarding do client cung cấp hay Host như căn cứ chọn origin. Chuẩn hóa IPv4, IPv4-mapped IPv6 và nhóm IPv6 /64. Dev mặc định nhóm theo peer loopback của proxy. Chỉ kiểm tra nguồn phân biệt trong CI qua fixture đáng tin cậy.
- Cặp (email chuẩn hóa, nguồn) áp dụng 5 lần sai trong cửa sổ trượt 15 phút, chặn 15 phút từ lần thứ năm. Request trong thời gian chặn không gia hạn; thành công xóa lịch sử cặp, hết chặn bắt đầu đếm lại. Độc lập với trạng thái khóa hành chính. Cùng mã/thông điệp và xử lý kiểm chứng tương đương cho email chưa đăng ký, tài khoản bị khóa và mật khẩu sai. Dùng dummy Argon2id cho trường hợp không xác minh tài khoản thật.
- Giới hạn bổ sung theo nguồn: 60 yêu cầu đăng nhập JSON được nhận trong 15 phút, gồm cả yêu cầu bị giới hạn theo cặp và email sai định dạng. Yêu cầu thứ 60 được xử lý và kích hoạt chặn các yêu cầu sau trong 15 phút. JSON không parse được bị từ chối ở lớp request, với giới hạn kích thước body và concurrency để tránh tạo state từ request lỗi. 429 trả `Retry-After` tính bằng giây làm tròn lên đến khi các giới hạn áp dụng cùng hết, phản hồi không phản ánh việc email tồn tại. Cập nhật nguyên tử, dọn state hết hạn theo [mô hình dữ liệu](data-model.md). Đo chi phí và ảnh hưởng của IP dùng chung trước nghiệm thu.
- Bootstrap chạy bằng CLI Backend với quyền vận hành, email và mật khẩu do vận hành cấp, nhập mật khẩu qua prompt ẩn, không qua argv. Khóa điều phối DB serialize bootstrap và thao tác có thể giảm ADMIN hoạt động. Sau khi đã có ADMIN, bootstrap từ chối kể cả trạng thái khóa. Kiểm tra sau khóa trong cùng transaction để giữ invariant khi cạnh tranh.
- Audit success của bootstrap, tài khoản hoặc thay đổi mật khẩu/quyền là một phần của transaction. Nếu audit thất bại, rollback thay đổi. Logout và reuse xử lý lỗi audit theo S1 bên dưới. Audit đăng nhập bị giới hạn và truy cập bị từ chối cần có sự kiện; khi audit lỗi không cấp quyền do lỗi và phát tín hiệu vận hành đã làm sạch.
- Admin chỉ có thao tác đọc audit. Giữ 90 ngày theo thời gian UTC. Filter ngay khi đọc. CLI vận hành chạy hằng ngày trên PostgreSQL để xóa theo lô audit đủ 90 ngày, phiên và hash refresh đã đến hạn tuyệt đối, cùng trạng thái giới hạn đã hết cửa sổ và hết chặn. Vận hành cấu hình tác nhân chạy CLI theo môi trường. Backend tự kiểm tra hiệu lực phiên trên mỗi yêu cầu. Dùng phân trang ổn định và giới hạn kích thước theo contract.

### Điều kiện triển khai sau Analyze

- **S1 — Commit thu hồi.** Logout và reuse ghi thu hồi trong transaction giữ khóa user/session. Chỉ insert audit nằm trong PostgreSQL savepoint. Khi rollback về savepoint thành công, tiếp tục commit thu hồi với khóa vẫn giữ, rồi trả 204 cho logout hoặc 401 SESSION_UNAVAILABLE cho reuse, kèm hành vi cookie theo OpenAPI. Phát cảnh báo cấu trúc sau khi commit, chỉ có mã sự kiện, mã tương quan sinh bởi server, loại thao tác và kết quả commit. Không ghi exception thô, SQL, thông tin xác thực hoặc nội dung request. Nếu mất kết nối, rollback savepoint thất bại hoặc kết quả commit không xác minh được, trả 503, không xác nhận thu hồi, không cấp hoặc đổi cookie và đóng transaction lỗi. Nếu DB không xác minh được trạng thái phiên, bảo vệ API theo nguyên tắc fail closed.
- **S2 — Quyền tại điểm ghi.** Mọi mutation có actor xác thực, gồm tạo/sửa tài khoản, đổi vai trò, khóa/mở khóa, reset và tự đổi mật khẩu, tái kiểm tra actor dưới khóa trong chính transaction ghi. Dùng thứ tự guard nếu cần → tất cả user liên quan theo UUID → session theo UUID → refresh token nếu cần. Sau khi lấy khóa, đọc lại trạng thái actor/target, thời hạn và thu hồi phiên, vai trò, quyền và cờ mật khẩu tạm thời. Khi thu hồi quyền commit trước, mutation bị từ chối và không ghi thành công. Khi mutation giữ khóa trước và còn đủ quyền tại điểm kiểm tra cuối, mutation được phép hoàn tất trước thu hồi. Xử lý logout, reuse, refresh và cleanup theo quy tắc khóa trong data model.
- **S3 — Ngân sách login.** Mặc định thay đổi theo môi trường: body tối đa 16 KiB (16.384 byte), tối đa 8 login đang xử lý mỗi instance và tối đa 4 lượt kiểm chứng Argon2id đồng thời mỗi instance, gồm hash giả và các luồng kiểm chứng mật khẩu khác. Slot được cấp ngay hoặc từ chối, không có hàng đợi chờ slot. Giới hạn lock/login request bằng timeout cấu hình hữu hạn. Với verifier của mutation, reserve slot trước giao dịch nếu cần xác minh mật khẩu; xác minh trước khóa khi có thể và so sánh lại giá trị kiểm chứng dưới khóa trước khi ghi. Cấu hình mặc định timeout nhận body 5 giây và wait lock 1 giây theo Research. Kiểm tra giới hạn body khi đọc stream, trả 413 LOGIN_BODY_TOO_LARGE; dùng 429 với Retry-After cho giới hạn nghiệp vụ 5/60, 503 SERVICE_UNAVAILABLE cho quá tải hoặc DB không khả dụng. Khi cổng admission đã đầy, trả 503 sớm. Với request đã được nhận, đánh giá body trước và giới hạn nghiệp vụ trước khi chạy Argon2id. Không checkout kết nối để đợi slot. Giao dịch nguồn ngắn, slot được lấy ngay trước đơn vị kiểm tra cặp; chỉ giữ kết nối thực sự cần để bảo đảm đếm cặp và kiểm tra lại credential. Giới hạn theo instance được tính cùng số worker và được kiểm thử trong topology vận hành. Xem tiêu chí đo trong Quickstart.
- **C1 và A1.** Refresh/logout trả 422 VALIDATION_ERROR khi X-Expected-Session hiện diện nhưng sai định dạng, trước mọi side effect. 409 SESSION_CONTEXT_CHANGED dùng cho UUID hợp lệ lệch phiên. Actor vận hành CLI lấy từ principal hiệu lực do hệ điều hành xác thực, lưu định danh riêng theo data model hoặc null nếu chưa xác minh được.

## Thiết kế Frontend

| Route dự kiến | Trạng thái hoặc quyền |
| --- | --- |
| `/login`, `/session-expired`, `/access-denied` | Trạng thái công khai, có đường quay lại phù hợp. Không ghi thông tin xác thực vào URL. |
| `/`, `/me`, `/me/password` | Application Layout, dashboard theo vai trò, My Profile và đổi mật khẩu cho phiên đầy đủ. Dashboard chỉ hiển thị điều hướng Feature 002. |
| `/account/change-required` | Phiên giới hạn. Chỉ đổi mật khẩu hoặc đăng xuất trên giao diện. |
| `/admin/users`, `/admin/users/new`, `/admin/users/:userId`, `/admin/audit` | ADMIN đầy đủ. Danh sách, tạo, sửa, khóa/mở khóa, reset, xem audit và phân trang. |

- Auth Context có trạng thái đang khôi phục, chưa đăng nhập, phải đổi mật khẩu và phiên đầy đủ. Mỗi reload thực hiện refresh cùng origin trước khi render Protected Routes. Dựa vào `must_change_password` để mở luồng bắt buộc đổi. Khi có phiên đầy đủ, gọi `/me` để lấy vai trò hiện tại và điều hướng; gọi tự động không đánh dấu hoạt động.
- Refresh single-flight trong mỗi tab và dùng Web Locks trên secure context để tuần tự hóa login, refresh, logout và đổi mật khẩu giữa các tab cùng origin. Các tab nhận thông báo vô hiệu hóa khi login thay phiên hoặc logout qua BroadcastChannel, không gửi access token, mật khẩu hoặc refresh token qua kênh. Khi đã biết session_id, refresh/logout gửi X-Expected-Session để phát hiện cookie đổi giữa các tab. 409 SESSION_CONTEXT_CHANGED hủy thao tác đang chờ và xóa trạng thái cũ; API giữ nguyên cookie. Reload không có context được khôi phục từ cookie hiện tại. Giữ access token trong Context, không lưu vào persistent browser storage. Khi thiếu cơ chế điều phối đáng tin cậy hoặc phản hồi refresh không xác định đã commit hay chưa, dừng tự retry và yêu cầu đăng nhập lại.
- Khi access hết hạn và API trả 401 do auth trước khi bắt đầu thao tác nghiệp vụ, thực hiện nhiều nhất một refresh và gửi lại yêu cầu một lần nếu thành công và session_id vẫn khớp yêu cầu ban đầu. Không retry mutation do lỗi mạng hoặc lỗi 5xx. Refresh 401 hoặc phiên đã thu hồi dẫn đến Session Expired. 403 thiếu vai trò dẫn đến Access Denied, 403 phải đổi mật khẩu dẫn đến trang bắt buộc đổi. 429 hiển thị thời gian chờ theo `Retry-After`. Dọn dữ liệu bảo vệ khi mất quyền; UI chỉ hỗ trợ điều hướng, quyền vẫn do Backend thực thi.
- Sau logout thành công, xóa token trong bộ nhớ và báo các tab xóa trạng thái. Nếu phản hồi không xác định, không tự khôi phục phiên trong lần chuyển trang hoặc reload khi chưa xác nhận logout hoặc đăng nhập chủ động. Có thể giữ cờ logout chưa xác nhận phi nhạy cảm theo origin; không dùng cờ này để báo thu hồi đã thành công.

## Ma trận traceability

Các ca DB dùng PostgreSQL thật và nhiều transaction/connection khi cần kiểm tra lock. Kiểm thử API chạy trực tiếp để chứng minh guard hoạt động độc lập với UI. Các ID bên dưới bao phủ toàn bộ spec.

| FR | Acceptance Scenarios | SC | Lớp kiểm chứng |
| --- | --- | --- | --- |
| 001, 005 | A1.1, A1.2, A2.5, A3.3, A4.3 | 001, 002, 007 | pytest API, Vitest, Playwright ba vai trò |
| 002 | A1.2, A1.3, A1.7, A1.8 | 002, 003 | pytest với đồng hồ kiểm soát, proxy và concurrent requests. Assert ngưỡng, reset, phân tách nguồn, canned errors, Retry-After và chống giả mạo header |
| 003, 004 | A1.1, A1.4, A1.5, A3.1 | 001, 002, 003 | pytest kiểm tra trước/đúng mốc, thu hồi, rotation/reuse và race với revoke. Playwright reload, hai tab và logout |
| 006 | A4.1, A4.2 | 003, 008 | pytest xác minh mật khẩu, revoke hai phiên và rollback. Playwright đổi mật khẩu và đăng nhập lại |
| 007, 008 | A1.1, A2.2, A2.3, A2.4, A2.5, A2.6, A2.7, A4.3 | 004, 006, 007, 008 | pytest email chuẩn hóa, lỗi định dạng, UUID, duplicate và race. Playwright quản trị tài khoản, đo thao tác |
| 009, 010 | A2.4, A2.5, A2.6 | 002, 003, 004 | pytest nhiều transaction; ít nhất 10 lượt cho mỗi tình huống cạnh tranh cập nhật ADMIN cuối. Playwright khóa/mở khóa |
| 011, 012 | A2.4, A2.5, A3.1, A3.2, A3.3 | 001, 002, 006 | pytest thử trực tiếp mọi endpoint quản trị với hai vai trò sai, kể cả privilege escalation. Vitest guards và E2E deep links |
| 013 | A1.6, A2.2, A5.1 | 005 | pytest token/cookie/header validation, CSRF, no-store kể cả lỗi, canary cho log, response, URL và artifact; rà cấu hình |
| 014 | A5.1, A5.2, A5.3 | 005, 009 | pytest đối chiếu từng action và outcome, quyền đọc, cấm sửa/xóa, biên 90 ngày, cleanup và lỗi audit; Playwright audit list |
| 015 | A2.1 | 004, 005 | pytest CLI và DB; ít nhất 10 lượt bootstrap cạnh tranh, rà OpenAPI thiếu public route và output không chứa secret |
| 016 | A3.2 | 002, 006 | pytest kiểm tra deny-by-default và rà các ô ma trận, migration và contract để xác nhận không có schema hoặc API ca bệnh |
| 017 | A4.3, A4.4, A4.6 | 002, 003, 008 | pytest ma trận phiên giới hạn cho cả ADMIN, reset/revoke, race với login/refresh và đổi mật khẩu. Playwright onboarding/reset |
| 018 | A4.2, A4.5 | 008 | pytest 7/8/128/129, whitespace và Unicode theo chuỗi gốc, blocklist/mẫu dễ đoán; test cấp/reset/đổi và bootstrap |

SC-004 cũng áp dụng ít nhất 10 lượt cho tạo email trùng. SC-007 thu thời gian thủ công theo điểm bắt đầu/kết thúc trong spec. Đối chiếu OpenAPI sinh từ FastAPI với contract đã duyệt, kể cả mã lỗi, header, cookie, role và pagination, trước khi Antigravity tích hợp.

## Rollout và tiêu chí duyệt

Codex Backend → Independent Review → User-approved Merge → Antigravity Frontend → Independent Review → User-approved Merge → Integration → CI → Acceptance. Dùng workflow PR hiện có, thêm case Feature 002 trên stack thật và giữ các lượt readiness lên/xuống cùng toàn bộ regression Foundation. Không lưu trace, video hoặc HAR có credential theo mặc định. Thực hiện rà canary trên output và artifact có thể phát sinh.

Người dùng đã duyệt opaque refresh, giới hạn nguồn 60 yêu cầu trong 15 phút, trusted proxy theo môi trường và cleanup hằng ngày. Chốt contract với Antigravity trước tích hợp. Với T046, dùng PR tích hợp từ nền main đã qua hai merge gate, chạy workflow PR hiện có sau khi người dùng cấp quyền tạo nhánh và kích hoạt CI. Ghi PR/run URL, PR head SHA, SHA checkout thực tế và Git tree được kiểm thử. T049 chỉ dùng lượt xanh có Git tree trùng revision nghiệm thu đã được người dùng xác nhận; nếu tree đổi, chạy lại CI. PR có lỗi cố ý chỉ phục vụ kiểm tra gate, đóng theo quyền được cấp và không merge. Các SC đang chờ bằng chứng triển khai.
