# Quickstart — Xác minh Feature 002

Hướng dẫn dùng sau khi Backend và Frontend đã triển khai. Đối chiếu [traceability trong Plan](plan.md#ma-trận-traceability), [OpenAPI](contracts/authentication.openapi.json) và [mô hình dữ liệu](data-model.md). Chỉ dùng tài khoản tổng hợp và DB PostgreSQL riêng.

## Chuẩn bị stack

### Chạy local nhanh trên Windows PowerShell

1. Tại thư mục repo, chạy `./backend/run_dev.ps1`. Lần đầu script hỏi email ADMIN, tạo mật khẩu tạm và secret ngẫu nhiên trong `.env.local`, bật PostgreSQL Compose, cài Backend dependencies, migrate DB và tạo ADMIN local khi DB chưa có ADMIN. `.env.local` đã bị Git ignore; không dùng file này cho production.
2. Nếu script báo vừa tạo ADMIN, xem email/mật khẩu tạm bằng `(Get-Content .env.local | Select-String '^DEV_ADMIN_')`; đổi mật khẩu ngay sau lần đăng nhập đầu. Nếu ADMIN đã tồn tại, script bỏ qua bootstrap và giữ nguyên tài khoản hiện tại.
3. Mở PowerShell khác, chạy `cd frontend`, `npm ci` (lần đầu) rồi `npm run dev`. Truy cập `http://127.0.0.1:5173`; Vite proxy `/api` đến Backend cổng 8000.
4. Dừng Backend bằng `Ctrl+C`; dừng DB bằng `docker compose stop db` tại repo root. Không dùng `docker compose down -v` nếu muốn giữ DB local.

Production phải được cấp `DATABASE_URL` và các `AUTH_*` secret từ secret manager/environment của môi trường triển khai; entrypoint production không đọc `.env.local` và không bootstrap tài khoản mặc định.

1. Dùng Python/uv và Docker Compose theo [Foundation Quickstart](../001-foundation/quickstart.md). Chuẩn bị riêng `DATABASE_URL` và `TEST_DATABASE_URL` cho DB thử được phép. Cấp khóa JWT/HMAC độc lập qua cấu hình ngoài Git. Chỉ hỗ trợ một Uvicorn worker; `AUTH_WORKERS` chỉ chấp nhận `1`, còn ngân sách cấu hình được giới hạn tối đa 8 login/4 verifier mỗi process. Khởi động production bằng `uv run --locked python -m app.main` hoặc console script `telemedicine-backend`; cả hai xác thực DB và auth config trước khi phục vụ. Production auth app từ chối khởi động nếu không qua entrypoint được quản lý; do đó không chạy `uvicorn app.main:app` trực tiếp. Refresh token sinh ngẫu nhiên, DB chỉ lưu hash.
2. Từ root chạy `docker compose up -d --wait db`. Trong `backend` chạy `uv sync --locked`, `uv run --locked alembic heads` và `uv run --locked alembic upgrade head` với biến môi trường đã cấp. Với DB thử thứ nhất, migrate từ trống. Với DB thử thứ hai, migrate qua `0001_foundation` rồi lên head; kiểm tra readiness và xác nhận chỉ có một head.
3. Từ `backend`, bootstrap bằng `uv run --locked python -m app.modules.authentication.cli bootstrap-admin`. Nhập password tạm qua prompt ẩn. Cleanup thủ công: `uv run --locked python -m app.modules.audit.cli cleanup`.
4. Khởi động production bằng entrypoint một worker ở bước 1. App Foundation không auth vẫn có thể chạy độc lập theo quickstart Foundation. Trong `frontend` chạy `npm ci` và `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`; xác nhận readiness Foundation.

## Lịch cleanup

Repository cung cấp systemd unit/timer tại `ops/telemedicine-auth-cleanup.{service,timer}` và installer `ops/install-auth-cleanup-timer.sh`. Timer chạy hằng ngày, bù lần chạy bị lỡ, lấy `DATABASE_URL` từ `/etc/telemedicine/backend.env` (operator phải provision ngoài repo với quyền hạn chế), và dùng `flock` để không chạy chồng. CLI trả nonzero khi lỗi; installer yêu cầu root, environment file đọc được và backend cài tại `/opt/telemedicine/backend`, sau đó enable/start timer và in lịch đã đăng ký.

Unit/timer được cấu hình trong repo nhưng chưa có bằng chứng đã cài hoặc kích hoạt trên môi trường triển khai. Việc cài, bật timer và kiểm tra `systemctl list-timers` thuộc operator trước acceptance. Thực thi thử một lần và xác minh exit code là kiểm tra riêng, không chứng minh timer đã chạy hằng ngày. Cleanup idempotent theo từng batch đã commit.

## Tái lập Backend regression cô lập

Trên Linux/WSL có Docker daemon hoạt động, chạy `bash ops/run-backend-regression.sh` từ repo root. Script tạo container PostgreSQL mới từ đúng Foundation image digest trên network riêng, sinh password/canary tổng hợp, tạo hai database kiểm thử, che credential khỏi GitHub Actions, quét logs trước khi in, áp dụng migration, chạy full pytest suite không marker/file filter, concurrency gate riêng, Foundation regression riêng, Ruff, format, lock check và OpenAPI contract. Script xóa container, network và logs tạm khi thoát; không gắn hoặc kết nối volume Compose hiện có. Không dùng credential test vào môi trường khác.

## Nghiệm thu luồng thật

| Luồng | Thao tác và kết quả mong đợi |
| --- | --- |
| Bootstrap và phiên giới hạn | Đăng nhập bằng mật khẩu tạm thời. Chỉ vào luồng đổi mật khẩu; gọi trực tiếp API quản trị vẫn bị từ chối. Đổi thành công, đăng nhập lại bằng mật khẩu mới để có quyền ADMIN. |
| Quản trị và RBAC | Tạo DOCTOR và STAFF, thử email sai định dạng và email trùng sau chuẩn hóa. Đổi mật khẩu tạm thời của từng tài khoản. Gọi từng API ADMIN bằng hai vai trò đó và kiểm tra truy cập bị từ chối. Đo SC-007 theo spec. |
| Phiên | Tạo hai browser contexts cho nhiều thiết bị và hai tab chung một context. Kiểm tra reload, refresh tuần tự, đổi tài khoản ở tab khác trong khi một yêu cầu đang chờ refresh, và logout hiện tại. Xác nhận yêu cầu cũ không được gửi dưới phiên mới, rồi khóa, đổi vai trò và reset để kiểm tra thu hồi mọi phiên. Kiểm tra trước/đúng mốc idle và absolute bằng test clock. |
| Token và cleanup | Kiểm tra JWT access có hiệu lực tối đa 900 giây và không vượt hạn tuyệt đối. Kiểm tra PostgreSQL chỉ lưu SHA-256 của opaque refresh. Dùng fixture gửi lại token đã xoay để xác minh Backend thu hồi phiên liên quan. Kiểm tra CLI chạy hằng ngày dọn audit đủ 90 ngày, phiên và hash đến hạn tuyệt đối, cùng trạng thái giới hạn hết cửa sổ và hết chặn. Xác nhận hash đã dùng được giữ đến hạn tuyệt đối và hiệu lực phiên độc lập với cleanup. |
| Proxy và giới hạn | Thử peer trực tiếp, proxy trong allowlist ghi đè một IP vào `X-Forwarded-For`, header giả từ peer ngoài allowlist và fallback khi header từ proxy tin cậy không hợp lệ. Đối chiếu giới hạn cặp email–nguồn và cửa sổ nguồn 60 lượt/15 phút. Lượt thứ 60 vẫn theo chính sách cặp, lượt sau bị chặn theo nguồn trong 15 phút kể từ lượt thứ 60. Đối chiếu phản hồi chung và `Retry-After`. |
| Quyền và audit | Tạo tình huống cạnh tranh trên PostgreSQL với connection độc lập. Xác nhận giữ ADMIN cuối và chỉ một bootstrap. ADMIN đọc audit, DOCTOR/STAFF bị từ chối. Dùng bản ghi tổng hợp để thử biên 90 ngày, lỗi audit và cleanup. |
| Không rò rỉ | Kiểm tra header no-store, cookie, CSRF, validation/error response và rà log/artifact bằng giá trị canary. Ghi kết quả kiểm tra, không ghi giá trị canary. |

## Regression bổ sung sau Analyze

| Finding | Kiểm tra bắt buộc |
| --- | --- |
| S1 | Dùng PostgreSQL thật, ít nhất hai connection. Gây lỗi insert audit có thể rollback ở savepoint, giữ transaction thu hồi tại điểm đồng bộ, rồi chạy refresh cạnh tranh trên cùng phiên. Thử cả logout và reuse. Sau commit không có refresh kế nhiệm được cấp và access cũ bị từ chối. Logout trả 204, reuse trả 401. Thử mất kết nối hoặc commit chưa xác minh: trả 503, không đổi cookie hay xác nhận thu hồi. Kiểm tra cảnh báo không chứa canary. |
| S2 | Với reset, tạo/sửa, đổi role, khóa/mở khóa và đổi mật khẩu, chạy hai thứ tự commit với thao tác thu hồi quyền actor. Thu hồi trước điểm kiểm tra cuối thì API từ chối, không ghi dữ liệu hoặc audit thành công; mutation được phân xử trước thì kết quả tuần tự hợp lệ. Dùng điểm đồng bộ và timeout hữu hạn, xác nhận không deadlock và giữ ADMIN cuối. |
| S3 | Body 16.384 byte không bị 413 chỉ vì kích thước; 16.385 byte bị 413, kể cả stream không Content-Length. Dùng ít nhất 16 nguồn thử độc lập với verifier có điểm đồng bộ; quan sát tối đa 8 login đang xử lý và tối đa 4 verifications mỗi instance, lượt vượt sức chứa nhận 503 mà không vào hàng đợi slot. Xác nhận lượt bị từ chối vì hết slot không checkout kết nối PAIR; đo peak checkout, RAM, CPU và xác nhận giải phóng slot sau lỗi/hủy. Khi đủ tài nguyên, kiểm thử riêng 429 ở ngưỡng 5/60. |
| C1 | Trên cả refresh và logout, header UUID sai trả 422 VALIDATION_ERROR, UUID hợp lệ lệch phiên trả 409 SESSION_CONTEXT_CHANGED. Không Set-Cookie, không xoay vòng hoặc thu hồi trong cả hai ca. |
| A1 | Bootstrap với nguồn principal OS đã xác minh ghi OPERATOR cùng operator_ref và id tài khoản null. Khi không xác minh được, ghi null. Dữ liệu tự khai không đổi actor. Đọc audit bằng ADMIN và rà log/response không lộ dữ liệu ngoài trường được phép. |
| G1 | Ghi URL PR/run, PR head SHA, checkout SHA thực tế và Git tree của lượt CI xanh. Đối chiếu tree với revision Final Acceptance. Khi khác, thu bằng chứng CI mới. Tách riêng kiểm tra âm trên PR thử khỏi PR nghiệm thu. |

## Kiểm thử và CI

- Từ `backend`, chạy `uv lock --check`, `uv run --locked ruff check --no-cache .`, `uv run --locked ruff format --check .` và `uv run --locked pytest` với PostgreSQL thử. Mỗi bộ đo race sử dụng connection riêng và điểm đồng bộ. Không thay clock của host hoặc chờ đủ 8 giờ hay 90 ngày.
- Từ `frontend`, chạy `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run test`, `npm run build` và `npx --no-install playwright install chromium`. Với API và DB thật, chạy `npm run test:e2e -- --grep-invert 'real backend stopped' --trace off --retries 0`. Chạy riêng ca backend stopped theo Foundation Quickstart.
- Trên GitHub Actions, giữ kiểm tra Foundation và chạy migration, toàn bộ pytest, frontend checks và Chromium E2E. Ba job Backend, Frontend và Playwright E2E chạy độc lập trên cùng SHA. Backend và E2E khởi tạo PostgreSQL 17.9 riêng trên từng runner. Cache uv, npm và Chromium theo lockfile; cài đặt vẫn kiểm tra lockfile và Chromium vẫn cài system dependencies của runner. Khi chạy auth/admin cục bộ, dùng DB E2E mới đã migrate và bootstrap ADMIN tạm thời cho mỗi lượt chạy. Project Chromium phụ thuộc project onboarding ADMIN. Project readiness chạy độc lập, kể cả khi FastAPI đã dừng. Dùng credential tổng hợp sinh riêng mỗi lượt, mask trước khi dùng và không bật artifact chứa cookie, token hoặc password. Ghi SHA, lệnh, kết quả và bằng chứng theo từng SC khi nghiệm thu.

## Bàn giao vận hành và checkpoint

- Operator chuẩn bị HTTPS, trusted proxy theo môi trường, secrets ngoài Git và PostgreSQL 17.9. Dùng Alembic từ lockfile, entrypoint FastAPI một worker và bootstrap ADMIN bằng prompt ẩn. Kiểm tra readiness qua proxy trước bàn giao.
- Cleanup timer còn chờ operator cài và kích hoạt trên môi trường triển khai. Sau khi được cấp quyền, dùng installer ở mục Lịch cleanup, kiểm tra lịch bằng `systemctl list-timers telemedicine-auth-cleanup.timer` và theo dõi kết quả thực thi qua `journalctl -u telemedicine-auth-cleanup.service`. Lưu bằng chứng lịch và kết quả chạy thực tế đã lọc. CI xác minh CLI, retention và tính idempotent.
- [T049](tasks.md#đối-chiếu-nghiệm-thu-t047--2026-12-05) đã nghiệm thu sau T048 GO, finding MEDIUM CLOSED. [Full-stack CI 47392364520](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/47392364520), PR head `973d7e78be1f38b7bbfeb0d9fedf7e5badf06e17`, checkout `af70a7117ddd19ae5917050f522c0bde28451bcd`, tree chung `92e5c3d81727bed097316da3442f7d856b14a681`, Backend 548/548, Frontend 60/60, Playwright 10/10 PASS. CI cuối đo tự động hồ sơ ADMIN/DOCTOR/STAFF lần lượt 579/386/370 ms và tạo/tìm tài khoản ADMIN 504 ms. Người dùng chấp thuận ngoại lệ dùng số đo tự động tại T049. Phép đo thủ công chưa thực hiện. Hồ sơ cập nhật sau CI. Người dùng thực hiện merge [PR #16](https://github.com/duy-301205/telemedicine-ai-assistant/pull/16) trên head đã duyệt, rồi xác nhận merge trên main trước khi mở phạm vi Feature 003.
