# Quickstart — Xác minh Feature 002

Hướng dẫn dùng sau khi Backend và Frontend đã triển khai. Đối chiếu [traceability trong Plan](plan.md#ma-trận-traceability), [OpenAPI](contracts/authentication.openapi.json) và [mô hình dữ liệu](data-model.md). Chỉ dùng tài khoản tổng hợp và DB PostgreSQL riêng.

## Chuẩn bị stack

1. Dùng Python/uv, Node/npm và Docker Compose theo [Foundation Quickstart](../001-foundation/quickstart.md). Chuẩn bị riêng `DATABASE_URL` và `TEST_DATABASE_URL` cho các DB thử được phép. Cấp khóa ký access JWT và khóa HMAC định danh rate limiting độc lập qua cấu hình an toàn ngoài Git. Refresh token sinh ngẫu nhiên lúc chạy và PostgreSQL chỉ lưu hash. Cấu hình origin dev `http://127.0.0.1:5173`, profile loopback và mặc định không tin forwarding header. Tên cấu hình sẽ được công bố cùng CLI triển khai.
2. Từ root chạy `docker compose up -d --wait db`. Trong `backend` chạy `uv sync --locked`, `uv run --locked alembic heads` và `uv run --locked alembic upgrade head` với biến môi trường đã cấp. Với DB thử thứ nhất, migrate từ trống. Với DB thử thứ hai, migrate qua `0001_foundation` rồi lên head; kiểm tra readiness và xác nhận chỉ có một head.
3. CLI dự kiến từ `backend`: `uv run --locked python -m app.modules.authentication.cli bootstrap-admin`. Vận hành nhập email và mật khẩu tạm thời qua prompt, sau đó chạy lại một lần để xác nhận bị từ chối. CLI cleanup audit dự kiến: `uv run --locked python -m app.modules.audit.cli cleanup`. Hai entrypoint chỉ chạy được sau Implement.
4. Chạy `uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers` trong `backend`. Giữ `--no-proxy-headers` khi phục vụ Feature 002 để limiter nhận peer gốc và áp dụng allowlist trước khi đọc forwarding header. Khi đổi số worker, cấu hình `AUTH_WORKERS` bằng số worker thực tế để chia đúng ngân sách instance. Trong `frontend` chạy `npm ci` và `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`. Mở origin dev và kiểm tra `/api/health/ready` trả đúng contract Foundation qua proxy.

## Lịch cleanup

Lập lịch hằng ngày bằng tác nhân vận hành của môi trường, chạy từ `backend` với lệnh `uv run --locked python -m app.modules.audit.cli cleanup` và nạp `DATABASE_URL` từ cấu hình an toàn. Cấu hình cảnh báo khi lệnh trả mã khác 0. Có thể chạy lại cùng lệnh vì mỗi lô đã commit chỉ xóa dữ liệu đủ hạn.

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
- Trên GitHub Actions, giữ kiểm tra Foundation và chạy migration, pytest, frontend checks, Chrome E2E trên cùng PostgreSQL service. Dùng credential tổng hợp sinh riêng mỗi lượt, mask trước khi dùng và không bật artifact chứa cookie, token hoặc password. Ghi SHA, lệnh, kết quả và bằng chứng theo từng SC khi nghiệm thu.
