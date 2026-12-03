# Quickstart — Kiểm thử Feature 003

Hướng dẫn dự kiến áp dụng sau nghiệm thu 002 và khi 003 đã triển khai. Dùng quy trình bootstrap, đăng nhập và cấp quyền của 002. Cập nhật lệnh và kết quả mong đợi theo contract quyền đã duyệt. Mọi PDF, kết quả JSON và dữ liệu Playwright đều là tổng hợp. Dùng DB và thư mục lưu riêng cho mỗi lượt kiểm thử. Lệnh baseline lấy từ [Foundation Quickstart](../001-foundation/quickstart.md). Xem [OpenAPI](contracts/medical-record.openapi.json) cho payload HTTP và [data model](data-model.md) cho nội dung fixture.

## Khởi động local

1. Chuẩn bị Python theo `backend/.python-version`, uv, Node 24 theo `frontend/.node-version`, npm, Docker Compose v2 và Chromium Playwright. Chuẩn bị DB thử theo Foundation và chạy `docker compose up -d --wait db`.
2. Trong terminal Backend đặt `DATABASE_URL` và `TEST_DATABASE_URL` trỏ đúng DB thử, `MEDICAL_RECORD_STORAGE_ROOT` là đường dẫn tuyệt đối do người vận hành cấp, nằm ngoài webroot. Lượt chạy mạng chỉ dùng HTTPS nội bộ cùng origin. Playwright đăng nhập với tài khoản thử riêng, lấy thông tin đăng nhập qua cấu hình test phía runner.
3. Từ `backend/` chạy `uv sync --locked`, `uv run --locked alembic upgrade head`, `uv run --locked alembic current` và `uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000`. Xác nhận head của Medical Record và readiness trả 200. Dùng DB cô lập thứ hai để thử downgrade về head của Authentication rồi upgrade lại.
4. Từ `frontend/` chạy `npm ci` và `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`. Mở trình duyệt tại `http://127.0.0.1:5173`, đăng nhập với tài khoản thử được cấp quyền, tạo hai ca và đọc lại chi tiết. Tải fixture khớp, mở lại PDF và đối chiếu mọi mục mock. Tải PDF không khớp vào ca khác, xác nhận PDF hiển thị và không có citation.
5. API smoke: dùng client lấy access token qua luồng đăng nhập Authentication. Tạo ca, gửi byte PDF với Content-Type và tên file theo contract, đọc nội dung và so byte, đọc kết quả not_started rồi POST xử lý. Quan sát 201 khi lưu, 409 khi gửi PDF lần hai, 401 khi bỏ token, 404 khi ghép ID tài liệu với ca khác. Giữ token ngoài lịch sử và log.

## Ma trận nghiệm thu

| FR / SC | pytest | Vitest | Playwright / review |
| --- | --- | --- | --- |
| FR-001, FR-010 / SC-001 | Tạo/tra cứu DB, hai UUID khác nhau, cursor, mã không tồn tại | Danh sách trống, chi tiết thiếu PDF, loading/error | Tạo hai ca, tải lại và mở lại đúng chi tiết trên stack thật |
| FR-002, FR-003, FR-005 / SC-002 | 1/2/3 trang, đúng cap và vượt một byte có/không Content-Length, rỗng, giả đuôi, sai media, hỏng, mã hóa, PDF ảnh, tên giống; so byte và metadata; hai upload cạnh tranh; inject lỗi ở staging, publish, rollback và commit không rõ; đọc lại sau retry | Tên lỗi và chọn lại, chờ/hoàn thành, phản hồi mất và refresh, 409 và PDF đã lưu | Upload, xem đủ trang, tải lại còn PDF; so ca với file cùng tên; thử gửi lần hai |
| FR-004 / SC-003 | Phiên thiếu/hết hạn, sai quyền vai trò hoặc ca, ADMIN thiếu quyền, ID chéo ca, path traversal, symlink/reparse point, lỗi không lộ path, auth trước đọc body | Protected routes, reset state khi đăng xuất hoặc mất quyền | Đăng nhập bằng tài khoản thử có quyền khác nhau, kiểm list/detail/PDF/mock và yêu cầu trực tiếp thiếu quyền |
| FR-006, FR-007, FR-008 / SC-004 | Cặp fixture, đủ năm nhóm, vùng/số trang/digest sai, số không hữu hạn, nguồn sai tài liệu, retry và đồng thời | Thứ tự nhóm, nhãn, thiếu dữ liệu; chuyển trang, tính rect sau resize, bỏ kết quả request cũ | So PDF thực trên canvas với vùng đã đối chiếu trước, kiểm trang 2 và mẫu crop/rotation khi đổi kích thước |
| FR-006, FR-009 / SC-005 | Ngoài fixture gồm trùng tên và sửa byte; 0 mục | Phân biệt no_fixture, succeeded thiếu nhóm và failed | PDF lạ hiển thị, đủ năm nhóm thiếu dữ liệu, không có nút trích dẫn |
| FR-010 / SC-006 | Fault injection DB, storage, provider và gọi lại POST với cùng document | Năm trạng thái lỗi và thử lại; giữ PDF khi mock lỗi, không dùng kết quả ca cũ | Tạo lỗi từng request bằng intercept dùng một lần, bỏ intercept rồi xác nhận retry; bổ sung phục hồi backend/provider trong integration test pytest |
| FR-011 / SC-007 | Kiểm fixture/digest và canary vắng trong log, nội dung và header nhạy cảm | Nhãn Mock AI ở output | Review diff/synthetic fixture, xác nhận 100% bằng chứng mock có nhãn nguồn |

Dùng bộ mẫu hợp lệ ở đúng giới hạn và một mẫu vượt đúng một byte. Rà bằng mắt nội dung tổng hợp và vùng nguồn kỳ vọng trước khi dùng fixture làm oracle. PostgreSQL thật kiểm constraint và cạnh tranh. Fault injection kiểm commit thất bại trước và sau khi DB đã ghi. Khi kiểm phục hồi, ghi dữ liệu đầu vào, lệnh, trạng thái mong đợi, kết quả thực tế và lỗi còn mở.

## Lệnh kiểm thử và tích hợp CI

- Backend từ `backend/`: `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked pytest`. Thêm kiểm hợp đồng giữa runtime và OpenAPI cho operation, auth, status, error và nội dung binary trong pytest. Dùng DB PostgreSQL cô lập và storage tạm khi fault injection.
- Frontend từ `frontend/`: `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run build`, `npm run test`, `npx playwright install chromium`, rồi `npm run test:e2e -- --grep 'medical record' --trace off` khi FastAPI và DB đang chạy. Gắn nhãn test E2E mới để CI chọn đúng lượt stack đang chạy, giữ lượt Foundation backend-stopped theo hướng dẫn gốc.
- Dùng workflow Foundation hiện có, giữ tất cả regression tests và kiểm log canary. Đặt storage vào thư mục tạm trên runner, tài khoản thử có che thông tin đăng nhập và tắt trace cho tình huống nhập mật khẩu. Chạy Playwright mới ở lượt backend đang chạy sau khi Frontend đã tích hợp. CI không nhận secret demo thật.
- Kết quả SC-001–SC-007 chỉ ghi vào bằng chứng nghiệm thu Web/Mock. KPI nghiên cứu dùng dữ liệu, điều kiện đo và quy trình trong PROJECT.md.
