# Implementation Plan: Feature 003 — Medical Record Management

**Branch**: `codex/update` | **Date**: 2026-12-03 | **Spec**: [Feature 003](spec.md)

**Trạng thái** — Thiết kế cập nhật 2026-12-05. Feature 002 đã merge theo [PR #16](https://github.com/duy-301205/telemedicine-ai-assistant/pull/16) tại `19f0780880b54bf13a7322f34a02eae031e480fa`. Người dùng duyệt D1–D6 ngày 2026-12-05. OpenAPI 0.3.0 là baseline triển khai.

**Input**: Phạm vi 3 User Stories, 11 FR, 7 SC và giới hạn MVP đã được người dùng duyệt.

## Summary

Mở rộng Modular Monolith Foundation bằng ba ranh giới: ca bệnh quản lý định danh và tra cứu, tài liệu tiếp nhận và phục vụ PDF đã kiểm quyền, trích xuất quản lý kết quả và gọi Mock AI Provider. FastAPI dùng chung engine PostgreSQL hiện có. React/Vite gọi API cùng origin, hiển thị PDF và trích dẫn trong chi tiết ca. Thiết kế theo [data model](data-model.md) và [OpenAPI](contracts/medical-record.openapi.json).

## Technical Context

- **Language/Version** — Python 3.12, TypeScript 5.9 và React 19.2. Giữ Node 22.17.1, npm 10.9.2 và Vite theo baseline.
- **Primary Dependencies** — FastAPI, SQLAlchemy, psycopg và Alembic hiện có. Dùng pypdf 7.2.0 để kiểm cấu trúc PDF. Đề xuất pdfjs-dist để render. Xem [research](research.md) về giấy phép và xác minh tương thích.
- **Storage** — PostgreSQL 17 cho ca, metadata và kết quả. Root lưu PDF riêng tư trên filesystem của server, volume bền vững nếu chạy container.
- **Testing** — pytest với PostgreSQL thật và storage tạm, Vitest cho trạng thái và tương tác React, Playwright Chromium trên stack thật.
- **Target Platform** — Windows local theo Foundation, Ubuntu CI, Chromium. Demo truy cập qua loopback hoặc nội bộ với HTTPS cùng origin.
- **Project Type** — Web và một ứng dụng Backend dạng Modular Monolith.
- **Performance Goals** — Kiểm thử với đúng biên đã duyệt. Đọc upload theo chunk có giới hạn, chỉ fetch tối đa 10 MiB để render, chỉ chạy Mock đồng bộ và cục bộ. Dùng SC của feature làm cổng nghiệm thu.
- **Constraints** — Một PDF bất biến mỗi ca, ít nhất một trang, 10 MiB. Chỉ dữ liệu tổng hợp, Mock AI, quyền demo nội bộ, bảo toàn readiness và CI Foundation.
- **Scale/Scope** — Demo nội bộ nhỏ, danh sách ca có phân trang, một instance server dùng storage cục bộ. Ba màn hình chính: danh sách/tạo ca, chi tiết và trình xem kèm panel kết quả trong chi tiết.

## Constitution Check

| Nguyên tắc | Trước nghiên cứu và kiểm lại sau thiết kế |
| --- | --- |
| I–II | Giữ nguyên PROJECT, MT1–MT3 và phạm vi phê duyệt. Kiểm vùng nguồn khi đổi độ phóng đại hoặc kích thước hiển thị PDF. Hội chẩn Zoom nằm ngoài phạm vi. |
| III–IV | Kết quả Mock gắn nhãn, đối chiếu đúng PDF, có vị trí nguồn hoặc dữ liệu thiếu. Giữ vai trò hỗ trợ chuẩn bị hội chẩn. |
| V, X | Dữ liệu tổng hợp, API có kiểm quyền, storage riêng, log đã lọc. Bằng chứng Web/Mock tách khỏi đánh giá nghiên cứu và lâm sàng. |
| VI–VII | Plan và contract chuẩn bị cho Tasks sau khi được duyệt. Codex và Antigravity dùng cùng contract, với checkpoint review trước tích hợp. |
| VIII–IX | Chỉ dùng điểm mở rộng Foundation trực tiếp. Một database, một filesystem root, một tiến trình ứng dụng, hai thư viện theo nhu cầu PDF. |

Rà trước thiết kế xác nhận phạm vi Web/Mock. Rà sau thiết kế xác nhận điều kiện truy vết, kiểm quyền, bảo vệ dữ liệu và bằng chứng nghiệm thu riêng. Quyền theo ca áp dụng D1–D6 đã duyệt.

## Project Structure

### Documentation (this feature)

- [research.md](research.md) — phương án, giấy phép và các bước xác minh dependency.
- [data-model.md](data-model.md) — dữ liệu, migration, trạng thái và nhất quán upload.
- [contracts/medical-record.openapi.json](contracts/medical-record.openapi.json) — giao diện HTTP dùng chung.
- [quickstart.md](quickstart.md) — quy trình chạy và ma trận nghiệm thu.

### Source Code (repository root)

```text
backend/
  app/core/                    # cấu hình và tích hợp guard Authentication
  app/modules/cases/           # định danh, tra cứu ca
  app/modules/documents/       # kiểm tra, lưu và đọc PDF
  app/modules/extraction/      # provider, kiểm kết quả và điều phối
  migrations/versions/         # revision của 003 sau head Authentication
  tests/                       # pytest, fixtures tổng hợp
frontend/
  src/features/medical-record/ # client, danh sách, tạo, chi tiết, PDF và panel
  e2e/                         # Playwright
.github/workflows/foundation.yml
```

**Structure Decision** — Tái sử dụng composition root và engine của Foundation. Router Feature 003 dùng xác thực 002 và kiểm quyền theo thao tác và phạm vi ca trước tra cứu hoặc đọc body upload. Lọc danh sách theo ca được phép; kiểm query ca–tài liệu và quyền trên ca trước khi trả file hay kết quả. Cases sở hữu tra cứu ca. Documents sở hữu lưu trữ và xác minh quan hệ ca–PDF. Extraction nhận tài liệu đã định danh, gọi provider và xác thực đầu ra trước khi lưu. Readiness tiếp tục dùng route và payload hiện tại.

### Luồng Web và bàn giao

- Route được bảo vệ `/medical-record/cases` cho danh sách và tạo ca, `/medical-record/cases/:caseId` cho chi tiết, upload, trình xem và panel. Dùng auth state và Design System 002. Desktop hai cột, màn hẹp xếp PDF và panel theo chiều dọc. Điều hướng nguồn cuộn tới trang đích nếu cần.
- Lấy nội dung PDF qua `AuthContext.authorizedRequest` với transport byte cùng origin, bearer trong header và phân loại lỗi như client 002. Chuyển `ArrayBuffer` sang `Uint8Array` và gọi PDF.js với `data`. API bỏ qua `Range` và trả 200 toàn bộ PDF tối đa 10 MiB. Không tạo URL chứa token, không persist byte hoặc kết quả. Chỉ render sau khi nhận 200 và đúng media type. Upload gửi PDF dạng byte qua callback tương tự và hiển thị trạng thái đang tải, hoàn thành hoặc lỗi.
- Dùng client Authentication 002 cho cơ chế refresh có điều phối. Chỉ phát lại sau 401 đã xác định là bị chặn trước tác dụng phụ. Khi lỗi mạng hoặc kết quả commit chưa rõ, tải lại danh sách hoặc chi tiết trước khi người dùng thử lại. Khi nhận 404 trên ca đang mở, xóa dữ liệu lâm sàng và hiển thị thông báo chung “Không tìm thấy ca hoặc bạn không có quyền truy cập”.

- Danh sách có trạng thái rỗng, nút tạo ca, điều hướng chi tiết theo mã và tải thêm. Chi tiết ca chưa có PDF hiển thị upload. Khi có PDF, tải byte có xác thực để render ngay trong trang. Đổi ca, mất quyền hoặc đăng xuất phải hủy request/render cũ và xoá trạng thái cũ.
- Sau upload hoặc mở lại ca, Web đọc kết quả. Nếu chưa xử lý thì gọi POST trích xuất một lần. Lỗi xử lý hiển thị thử lại trên PDF đã lưu. Trạng thái ngoài fixture kết thúc bình thường với năm nhóm thiếu và thông báo riêng.
- Trên desktop, PDF và panel nằm cạnh nhau, dùng Design System 002. Panel giữ thứ tự năm nhóm, dùng nút trích dẫn truy cập được bằng bàn phím, chuyển trang và đánh dấu vùng nguồn theo kích thước CSS của trang sau mỗi lần thay đổi độ phóng đại hoặc kích thước hiển thị.
- Codex hoàn thiện Backend Core, sau đó Antigravity tiếp nhận nhóm xác minh PDF và Backend Extraction. Frontend bắt đầu sau Backend Completion Gate trong Tasks. Hai bên dùng cùng contract và tích hợp trên revision chung trước review, CI và nghiệm thu.
- Kế hoạch pytest, Vitest, Playwright và các lệnh CI nằm trong [quickstart](quickstart.md).

### Điều kiện vận hành và dependency

- Dùng một root lưu trữ bền vững do người vận hành cấp và mô hình một instance. Người dùng duyệt đường dẫn/volume thực tế và quyền truy cập trước khi cấu hình demo.
- pypdf 7.2.0 đã duyệt và pin. Với pdfjs-dist, duyệt dependency và khoá bản sau các kiểm tra trong [research](research.md). Tương thích tĩnh đã được đối chiếu, build và browser smoke còn chờ triển khai.

### Resource Authorization D1–D6

| Thao tác | ADMIN | DOCTOR | STAFF |
| --- | --- | --- | --- |
| Tạo ca | Từ chối | Tự làm bác sĩ phụ trách | Chọn một DOCTOR đang hoạt động |
| Danh sách | Từ chối | Chỉ ca phụ trách hoặc có membership | Chỉ ca có membership |
| Chi tiết và metadata | Từ chối | Ca phụ trách hoặc có membership | Ca có membership |
| Upload và xem PDF | Từ chối | Ca phụ trách hoặc có membership | Ca có membership |
| Đọc kết quả, mở citation, chạy và thử lại Mock | Từ chối | Ca phụ trách hoặc có membership | Ca có membership |
| Xem danh sách thành viên, cấp hoặc thu hồi quyền | Từ chối | Chỉ bác sĩ phụ trách ca | Từ chối |

- **D1–D2.** Tạo ca và quyền ban đầu cùng giao dịch. DOCTOR tạo ca trở thành người phụ trách. STAFF chỉ định DOCTOR đang hoạt động và nhận membership ban đầu. Người tạo được ghi lại để truy vết. Khi membership của STAFF bị thu hồi, thông tin người tạo không cấp quyền.
- **D3.** Chỉ bác sĩ phụ trách cấp quyền cho tài khoản DOCTOR hoặc STAFF đang hoạt động qua bộ chọn giới hạn theo ca. Dùng một loại membership và thao tác PUT/DELETE idempotent. Quyền phụ trách không thể bị xóa qua API thành viên. ADMIN không đủ điều kiện nhận membership.
- **D5.** Backend dùng role và trạng thái tài khoản hiện hành từ 002, rồi kiểm quan hệ ca và tài liệu trước khi đọc nội dung hoặc xử lý. Tài khoản bị vô hiệu hóa bị chặn qua guard 002. Membership giữ nguyên dữ liệu khi khóa tài khoản, chỉ có thể dùng lại sau khi mở khóa, đăng nhập và đáp ứng role hiện hành. 002 thu hồi phiên khi khóa hoặc đổi role. Sau đăng nhập lại, DOCTOR/STAFF chỉ dùng membership còn tồn tại. ADMIN bị chặn kể cả khi còn membership. Quyền phụ trách chỉ khả dụng với role DOCTOR và được khôi phục khi role trở lại DOCTOR cùng phiên mới hợp lệ. Mở khóa hoặc đổi role không khôi phục membership đã xóa.
- **D6.** Mỗi ca có một bác sĩ phụ trách. Khi người phụ trách bị khóa hoặc đổi khỏi DOCTOR, thành viên hợp lệ vẫn làm nghiệp vụ. Quản lý thành viên tạm dừng đến khi bác sĩ phụ trách lại đủ điều kiện. Prototype không có chuyển phụ trách, nhiều cấp quản lý hoặc emergency access.
- **D4.** Chỉ bác sĩ phụ trách thu hồi, kể cả quyền của STAFF tạo ca. Sau khi thu hồi commit, yêu cầu mới của thành viên bị từ chối. Thao tác ghi tái kiểm tra quyền trước commit. Byte đã gửi có thể còn ở phía người nhận; Web dọn trạng thái khi chuyển ca, đăng xuất hoặc nhận lỗi quyền. Không duy trì kết nối để thu hồi dữ liệu đã gửi.
- Mở rộng phạm vi middleware HTTP 002 sang prefix `/api/medical-record` và dùng lại guard phiên và mật khẩu tạm. Với thao tác ghi, middleware kiểm Origin và CSRF trước guard bearer, cùng thứ tự 002. Lỗi điều kiện chung và quyền tạo/list theo role dùng 403. Yêu cầu trên ID ngoài quyền nhận cùng 404 với ID không tồn tại, kể cả quản lý thành viên của ca do bác sĩ khác phụ trách. Mọi phản hồi thuộc feature có `Cache-Control: no-store`. Dùng `X-User-Activity: 1` cho thao tác trực tiếp thành công. Fetch PDF nền và auto-run Mock không kéo dài idle.
- Dùng lại audit `ACCESS_DENIED` của 002 cho từ chối quyền. Dùng `CASE_CREATED`, `CASE_ACCESS_GRANTED` và `CASE_ACCESS_REVOKED` cho thay đổi thành công qua service audit hiện có. Thiết kế migration mở rộng allowlist/CHECK và đồng bộ enum API audit 002 với Frontend trước triển khai. Audit hiện không có cột case ID. MVP chỉ lưu actor, user đích nếu có và outcome; không đưa nội dung PDF, tên file, token hoặc metadata lâm sàng vào audit. Kiểm regression contract audit 002 khi mở rộng enum.

### Bộ chọn tài khoản

Danh sách User Management 002 dành cho ADMIN. STAFF dùng GET /api/medical-record/assignees để chọn DOCTOR đang hoạt động. Chỉ bác sĩ phụ trách gọi GET /api/medical-record/cases/{caseId}/member-candidates để chọn DOCTOR/STAFF đang hoạt động, loại người phụ trách và thành viên hiện hành. Hai API dùng cùng truy vấn User và chỉ trả UUID, display name, role. Phân trang cursor theo UUID tăng dần; truy vấn lại quyền và điều kiện ở mỗi trang. Khi ghi, kiểm lại tài khoản đích dưới khóa giao dịch. UI tải khi mở bộ chọn, tải thêm theo cursor và làm mới danh sách khi đích hết đủ điều kiện.

## Dashboard theo vai trò · 2026-12-12

T029–T030 dùng bảng hiện có 003–006, không đổi migration, dependency hoặc KPI. Đăng ký route tĩnh trước caseId. Dùng guard và visibility của 003, một câu SELECT với FILTER và EXISTS cho thống kê, truy vấn con cho trạng thái danh sách. So khớp report_current và confirmed_report_current qua phiên bản xác nhận. Kiểm thử contract, quyền, phân trang và vòng đời trên PostgreSQL thử riêng. Antigravity tích hợp theo medical-record.openapi.json.
