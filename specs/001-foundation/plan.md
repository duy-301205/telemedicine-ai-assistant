# Implementation Plan — 001 Foundation

**Git branch** — `001-foundation` | **Feature Spec Kit** — `001-foundation` | **Ngày** — 2026-12-02 | [Đặc tả](spec.md)

## Summary

Dựng nền tảng tối thiểu từ checkout hiện tại, gồm một backend Modular Monolith, một frontend và một PostgreSQL. Luồng kiểm tra trên trình duyệt xác nhận kết nối thực thông qua API sẵn sàng. Phạm vi nghiệm thu là FR-001–006 và SC-001–004.

## Technical Context

- Windows 10 x64, PowerShell 7 và Docker Compose v2 cho PostgreSQL local. Frontend và backend chạy trên host. GitHub Actions dùng runner Ubuntu 24.04 và PostgreSQL riêng cho từng job cần DB.
- Runtime, công cụ, khoảng phiên bản và quy tắc khóa dependency được chốt ở [research.md](research.md).
- Giao tiếp qua [OpenAPI](contracts/readiness.openapi.yaml). Dữ liệu của Foundation chỉ gồm cấu hình kỹ thuật và trạng thái sẵn sàng. Alembic làm nền cho migration sau này.
- Thành công được đo theo SC-001–004. Backend giới hạn mở kết nối PostgreSQL ở 2 giây và thời gian chạy câu lệnh ở 1 giây. UI giới hạn cả lượt gọi ở 5 giây và báo lỗi truy cập nếu hết hạn.

## Constitution Check

| Nguyên tắc | Trước nghiên cứu | Sau thiết kế |
| --- | --- | --- |
| I–II. Phạm vi, KPI | Đạt | Chỉ nền tảng, nghiệm thu bằng SC của Feature 001. KPI MT1–MT3 giữ theo PROJECT.md. |
| III–IV. Vai trò AI, nguồn | Đạt | Hợp đồng chỉ có trạng thái hạ tầng. AI, báo cáo và dữ liệu trích xuất thuộc feature sau. |
| V, X. Dữ liệu, bằng chứng | Đạt | DB thử cô lập, thông tin lỗi cố định, kiểm thử redaction. Kết quả mock và luồng thật được ghi riêng. |
| VI–VII. Quy trình, phân công | Đạt | OpenAPI duyệt trước khi tách việc. Có đối chiếu FR/SC và các cổng kiểm thử. Triển khai theo task Ready sau khi duyệt. |
| VIII–IX. Ngữ cảnh, đơn giản | Đạt | Rà soát checkout và tài liệu liên quan. Một backend, một frontend, một DB. |

Kết luận sau thiết kế: đạt ở mức tài liệu, không có ngoại lệ. Reviewer đối chiếu lại khi duyệt plan và trước merge.

## Project Structure

### Documentation (this feature)

```text
specs/001-foundation/
  spec.md
  plan.md
  research.md
  data-model.md
  quickstart.md
  contracts/readiness.openapi.yaml
```

### Source Code (repository root)

Cấu trúc dự kiến khi Implement.

```text
frontend/
  src/features/readiness/   # UI, client API và kiểm thử đơn vị
  e2e/                     # Playwright, chạy trên stack thật
backend/
  app/main.py              # FastAPI và ghép router
  app/core/                # cấu hình, kiểm tra lúc khởi động
  app/modules/readiness/   # router và điều phối phép kiểm tra
  app/db/                  # SQLAlchemy engine và truy vấn kiểm tra
  migrations/               # Alembic
  tests/                    # cấu hình, contract và tích hợp DB
compose.yaml
.env.example
.github/workflows/foundation.yml
```

Frontend đi qua API, không truy cập DB trực tiếp. Router readiness gọi dịch vụ trong module, dịch vụ gọi lớp DB. Feature sau thêm module dưới `backend/app/modules/` và giao diện tương ứng dưới `frontend/src/features/` khi có đặc tả duyệt. Frontend dùng đường dẫn tương đối `/api` qua proxy Vite trong local và E2E, tránh cấu hình CORS mở.

### Kết nối và xử lý lỗi

Mỗi lần kiểm tra, backend dùng SQLAlchemy với psycopg để mở kết nối ngắn và chạy `SELECT 1` thật. Dùng `NullPool` cho phép lần tiếp theo kết nối lại sau khi DB phục hồi. Khi kết nối hoặc truy vấn thất bại, backend trả 503 và thông báo theo contract. Không trả DSN, lỗi SQL hay stack trace. Backend kiểm tra URL cấu hình khi khởi động và chỉ nêu tên biến khi cấu hình sai. URL trỏ đến DB không hoạt động được phát hiện khi gọi readiness. UI phân biệt kết quả 503 hợp lệ với không nhận được phản hồi hợp lệ, kể cả lỗi proxy. Không dùng kết quả cũ để báo sẵn sàng.

### Kiểm thử, CI và truy vết nghiệm thu

| Phạm vi | Bằng chứng dự kiến |
| --- | --- |
| FR-001–003 / SC-001 | Một checkout sạch trên Windows, chạy theo quickstart, Playwright đi qua Vite, FastAPI và PostgreSQL thật. |
| FR-002–004 / SC-002 | pytest kiểm tra cấu hình thiếu và sai, bắt lỗi và kiểm tra log với giá trị kiểm thử nhận diện được. Dừng/khởi động lại DB cô lập để xác minh 503 rồi 200. Giả lập lỗi tại lệnh truy vấn sau khi mở kết nối để test ánh xạ lỗi. Vitest và Playwright kiểm tra hành vi UI khi API lỗi, gồm chạy với backend dừng. Trường hợp giả lập được ghi riêng với luồng thật. |
| FR-004 / SC-003 | GitHub Actions chạy trên PR, gồm Ruff, pytest và tích hợp DB, ESLint, Prettier, typecheck, build, Vitest và Playwright. Luồng thành công dùng commit hợp lệ. Luồng thất bại tạo một assertion sai có chủ đích trên nhánh tạm trong cùng repo và mở draft PR. Xác minh đúng bước test thất bại, ghi URL/SHA của hai lượt chạy rồi đóng PR mà không merge. Không dùng continue-on-error hay sửa workflow để tạo kết quả đỏ. |
| FR-005–006 / SC-004 | Xác minh ba ranh giới UI, dịch vụ và DB, một OpenAPI dùng chung và kết quả audit trong research.md. |

### Phối hợp song song

Sau khi người dùng duyệt plan và hai agent thống nhất contract, Codex phụ trách `backend/`, Compose và CI. Antigravity phụ trách `frontend/`, proxy cấu hình phía frontend, UI và kiểm thử trình duyệt. Antigravity có thể dùng fixture theo contract cho Vitest trong lúc backend được triển khai. Codex đối chiếu OpenAPI sinh từ FastAPI với phần readiness đã chốt. Hai bên thống nhất tên lệnh npm và cấu hình môi trường trước khi CI gọi chúng. E2E thật chỉ thực hiện khi frontend, backend và DB đã ráp nối. Thay đổi contract cần chốt chung trước khi sửa hai phía.

## Complexity Tracking

Không có ngoại lệ Constitution Check cần ghi nhận.
