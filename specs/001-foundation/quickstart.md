# Quickstart — Nghiệm thu Foundation

Các lệnh dưới đây là giao diện dự kiến sau Implement. Chạy từ checkout sạch trên Windows 11 x64 với PowerShell 7, Docker Compose v2, Node/npm và Python/uv theo [research.md](research.md).

## SC-001 — Kết nối thật

1. Từ thư mục gốc, sao chép mẫu bằng `Copy-Item .env.example .env`. Dùng giá trị dành riêng cho DB phát triển. Backend nhận `DATABASE_URL` qua `uv run --env-file ../.env` từ thư mục backend. Docker Compose đọc `.env` ở root và ánh xạ `127.0.0.1:15432` trên host đến cổng `5432` trong container. Nếu đã có `.env` từ cấu hình cũ, cập nhật cổng trong `DATABASE_URL` thành `15432`.
2. Chạy `docker compose up -d --wait db`.
3. Trong terminal backend, chạy `uv sync --locked`, `uv run --locked --env-file ../.env alembic upgrade head` rồi `uv run --locked --env-file ../.env uvicorn app.main:app --host 127.0.0.1 --port 8000`.
4. Trong terminal frontend, chạy `npm ci` và `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`. Mở `http://127.0.0.1:5173`, yêu cầu kiểm tra và xác nhận UI sẵn sàng. Network của trình duyệt hiện request `/api/health/ready` trả 200 qua proxy. Đồng thời chạy smoke Playwright không chặn request bằng mock.

## SC-002 — Lỗi và phục hồi

| Tình huống | Kiểm tra và kết quả |
| --- | --- |
| Thiếu hoặc sai cấu hình | Chạy test hai biến thể với giá trị canary giả. Backend dừng khi khởi động, chỉ nêu tên biến và loại lỗi. |
| Dịch vụ không truy cập được | Dừng tiến trình backend, giữ Vite và yêu cầu kiểm tra. UI báo không truy cập được dịch vụ. |
| Mất DB | Khởi động backend rồi chạy `docker compose stop db` trên DB thử riêng. UI báo DB chưa sẵn sàng, API trả 503 theo contract. |
| Truy vấn lỗi | pytest gây lỗi tại bước thực thi sau khi đã lấy được kết nối. Các phản hồi 503, log và CI không chứa canary. |
| Phục hồi | Chạy `docker compose up -d --wait db` và yêu cầu kiểm tra lại. UI báo sẵn sàng, backend giữ nguyên tiến trình. |

## SC-003–004 — Kiểm thử và rà soát

- Với DB kiểm thử PostgreSQL cô lập và cấu hình giả, chạy trong backend `uv run --locked ruff check .`, `uv run --locked ruff format --check .` và `uv run --locked pytest`. Bộ test tích hợp nhận `TEST_DATABASE_URL`, thiếu cấu hình thì báo thất bại. Nếu DB thử dùng mapping Compose local mặc định, URL từ host dùng `127.0.0.1:15432` và thông tin đăng nhập của DB thử. Dùng cổng thực tế nếu DB thử có mapping riêng. Khi chạy E2E, backend nhận URL của DB thử qua `DATABASE_URL`. CI dùng URL của PostgreSQL service theo cấu hình runner.
- Trong frontend chạy `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run build` và `npm run test`. Cài Chromium do phiên bản Playwright đã khóa chỉ định bằng `npx playwright install chromium` rồi chạy `npm run test:e2e` với stack thử đang chạy. CI cài thêm system dependency của Chromium trên Ubuntu.
- Ghi hai lượt CI theo [plan.md](plan.md), kèm tên bước thất bại của draft PR.
- Đối chiếu ba ranh giới module và hợp đồng với [plan.md](plan.md), [OpenAPI](contracts/readiness.openapi.yaml) và quyết định tái sử dụng trong [research.md](research.md).
