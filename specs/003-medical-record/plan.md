# Implementation Plan: Feature 003 — Medical Record Management

**Branch**: `codex/update` | **Date**: 2026-12-03 | **Spec**: [Feature 003](spec.md)

**Trạng thái** — Tạm dừng triển khai đến khi 002 hoàn thành và thiết kế quyền truy cập 003 được duyệt lại.

**Input**: Phạm vi 3 User Stories, 11 FR, 7 SC và giới hạn MVP đã được người dùng duyệt.

## Summary

Mở rộng Modular Monolith Foundation bằng ba ranh giới: ca bệnh quản lý định danh và tra cứu, tài liệu tiếp nhận và phục vụ PDF đã kiểm quyền, trích xuất quản lý kết quả và gọi Mock AI Provider. FastAPI dùng chung engine PostgreSQL hiện có. React/Vite gọi API cùng origin, hiển thị PDF và trích dẫn trong chi tiết ca. Thiết kế theo [data model](data-model.md) và [OpenAPI](contracts/medical-record.openapi.json).

## Technical Context

- **Language/Version** — Python 3.12, TypeScript 5.9 và React 19.2. Giữ Node/npm và Vite theo baseline repo.
- **Primary Dependencies** — FastAPI, SQLAlchemy, psycopg và Alembic hiện có. Đề xuất thêm pypdf để kiểm cấu trúc PDF và pdfjs-dist để render. Xem [research](research.md) về giấy phép và xác minh tương thích.
- **Storage** — PostgreSQL 17 cho ca, metadata và kết quả. Root lưu PDF riêng tư trên filesystem của server, volume bền vững nếu chạy container.
- **Testing** — pytest với PostgreSQL thật và storage tạm, Vitest cho trạng thái và tương tác React, Playwright Chromium trên stack thật.
- **Target Platform** — Windows local theo Foundation, Ubuntu CI, Chromium. Demo truy cập qua loopback hoặc nội bộ với HTTPS cùng origin.
- **Project Type** — Web và một ứng dụng Backend dạng Modular Monolith.
- **Performance Goals** — Kiểm thử với đúng biên đã duyệt. Đọc upload theo chunk có giới hạn, chỉ fetch tối đa 10 MiB để render, chỉ chạy Mock đồng bộ và cục bộ. Dùng SC của feature làm cổng nghiệm thu.
- **Constraints** — Một PDF bất biến mỗi ca, 1–2 trang, 10 MiB. Chỉ dữ liệu tổng hợp, Mock AI, quyền demo nội bộ, bảo toàn readiness và CI Foundation.
- **Scale/Scope** — Demo nội bộ nhỏ, danh sách ca có phân trang, một instance server dùng storage cục bộ. Ba màn hình chính: danh sách/tạo ca, chi tiết và trình xem kèm panel kết quả trong chi tiết.

## Constitution Check

| Nguyên tắc | Trước nghiên cứu và kiểm lại sau thiết kế |
| --- | --- |
| I–II | Giữ nguyên PROJECT, MT1–MT3 và phạm vi phê duyệt. Tọa độ hỗ trợ đổi kích thước trình xem. Điều khiển Zoom nằm ngoài scope. |
| III–IV | Kết quả Mock gắn nhãn, đối chiếu đúng PDF, có vị trí nguồn hoặc dữ liệu thiếu. Giữ vai trò hỗ trợ chuẩn bị hội chẩn. |
| V, X | Dữ liệu tổng hợp, API có kiểm quyền, storage riêng, log đã lọc. Bằng chứng Web/Mock tách khỏi đánh giá nghiên cứu và lâm sàng. |
| VI–VII | Plan và contract chuẩn bị cho Tasks sau khi được duyệt. Codex và Antigravity dùng cùng contract, với checkpoint review trước tích hợp. |
| VIII–IX | Chỉ dùng điểm mở rộng Foundation trực tiếp. Một database, một filesystem root, một tiến trình ứng dụng, hai thư viện theo nhu cầu PDF. |

Cả hai lượt rà đều đủ điều kiện về phạm vi và thiết kế. Các quyết định vận hành ở cuối Plan vẫn cần người dùng duyệt.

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

- Danh sách có trạng thái rỗng, nút tạo ca, điều hướng chi tiết theo mã và tải thêm. Chi tiết ca chưa có PDF hiển thị upload. Khi có PDF, tải byte có xác thực để render ngay trong trang. Đổi ca, mất quyền hoặc đăng xuất phải hủy request/render cũ và xoá trạng thái cũ.
- Sau upload hoặc mở lại ca, Web đọc kết quả. Nếu chưa xử lý thì gọi POST trích xuất một lần. Lỗi xử lý hiển thị thử lại trên PDF đã lưu. Trạng thái ngoài fixture kết thúc bình thường với năm nhóm thiếu và thông báo riêng.
- Panel giữ thứ tự năm nhóm, dùng nút trích dẫn truy cập được bằng bàn phím, chuyển trang và đánh dấu vùng nguồn theo kích thước CSS của trang.
- Codex Backend trên `codex/update` → review và duyệt merge `main` → Antigravity đồng bộ `main`, làm Frontend trên `antigravity/update` → review và duyệt merge `main` → tích hợp stack thật → CI → Acceptance. CI kiểm tra hồi quy ở từng lượt review. Hai bên xác nhận contract trước khi tích hợp.
- Kế hoạch pytest, Vitest, Playwright và các lệnh CI nằm trong [quickstart](quickstart.md).

### Quyết định cần duyệt cùng Plan

- Chốt ma trận quyền tạo/list/xem ca, upload/xem PDF và đọc/chạy lại mock cho ADMIN, DOCTOR và STAFF. Xác định người cấp/thu hồi quyền từng ca, nguồn lưu quyền và thời điểm thay đổi quyền có hiệu lực. ADMIN không mặc nhiên có quyền xem hồ sơ.
- Đồng bộ protected routes, luồng hết hạn/refresh/đăng xuất, lỗi xác thực và cách phản hồi truy cập trái phép với contract 002. Chốt 403/404 cho trường hợp có thể làm lộ sự tồn tại của ca. Lập lại mốc migration sau head thực tế của Authentication và rà audit nghiệp vụ để tránh ghi nội dung hồ sơ.
- Dùng một root lưu trữ bền vững do người vận hành cấp và mô hình một instance. Người dùng duyệt đường dẫn/volume thực tế và quyền truy cập trước khi cấu hình demo.
- Đề xuất pypdf và pdfjs-dist. Cần duyệt thêm dependency và khoá bản sau các kiểm tra trong [research](research.md). Tương thích tĩnh đã được đối chiếu, build và browser smoke còn chờ triển khai.
