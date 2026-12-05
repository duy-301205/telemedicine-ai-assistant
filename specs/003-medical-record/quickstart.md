# Quickstart — Kiểm thử Feature 003

Hướng dẫn dự kiến áp dụng khi 003 đã triển khai. Dùng quy trình bootstrap và đăng nhập của 002, cùng [chính sách quyền theo ca](plan.md#resource-authorization-d1d6). Mọi PDF, kết quả JSON và dữ liệu Playwright đều là tổng hợp. Dùng DB và thư mục lưu riêng cho mỗi lượt kiểm thử. Lệnh baseline lấy từ [Foundation Quickstart](../001-foundation/quickstart.md). Xem [OpenAPI](contracts/medical-record.openapi.json) cho payload HTTP và [data model](data-model.md) cho nội dung fixture.

## Khởi động local

1. Chuẩn bị Python theo `backend/.python-version`, uv, Node 22.17.1 theo `frontend/.node-version`, npm 10.9.2, Docker Compose v2 và Chromium Playwright. Chuẩn bị DB thử theo Foundation và chạy `docker compose up -d --wait db`.
2. Trong terminal Backend đặt `DATABASE_URL` và `TEST_DATABASE_URL` trỏ đúng DB thử, `MEDICAL_RECORD_STORAGE_ROOT` là đường dẫn tuyệt đối tới thư mục riêng đã được người vận hành tạo, nằm ngoài webroot. Tài khoản Backend phải có quyền đọc/ghi và tạo hard link trên cùng filesystem. Chỉ cấp quyền ghi cho Backend và operator, kiểm ACL kế thừa trên Windows. Dùng thư mục tạm riêng cho test. Upload/đọc PDF trả 503 STORAGE_UNAVAILABLE nếu root thiếu hoặc không hợp lệ. Lượt chạy mạng chỉ dùng HTTPS nội bộ cùng origin. Playwright đăng nhập với tài khoản thử riêng, lấy thông tin đăng nhập qua cấu hình test phía runner.
3. Từ `backend/` chạy `uv sync --locked`, `uv run --locked alembic upgrade head`, `uv run --locked alembic current` và `uv run --locked telemedicine-backend`. Xác nhận head của Medical Record và readiness trả 200. Dùng DB cô lập thứ hai để thử downgrade về head của Authentication rồi upgrade lại.
4. Từ `frontend/` chạy `npm ci` và `npm run dev -- --host 127.0.0.1 --port 5173 --strictPort`. Mở trình duyệt tại `http://127.0.0.1:5173`, đăng nhập với tài khoản thử được cấp quyền, tạo hai ca và đọc lại chi tiết. Tải fixture khớp, mở lại PDF và đối chiếu mọi mục mock. Tải PDF không khớp vào ca khác, xác nhận PDF hiển thị và không có citation.
5. API smoke: đăng nhập theo Authentication 002. Với mọi thao tác ghi, gửi Origin đúng cấu hình và `X-CSRF-Protection: 1`. Với bearer hợp lệ, tạo ca, gửi byte PDF với Content-Type và tên file theo contract, đọc PDF và so byte, đọc `not_started` rồi POST xử lý. Kiểm 201 khi lưu, 409 khi gửi lần hai, 401 khi thiếu bearer trên request hợp lệ, 403 khi thiếu CSRF và cùng 404 khi sai cặp ca–tài liệu hoặc ca ngoài quyền. Kiểm 200 toàn bộ PDF khi gửi Range và `Cache-Control: no-store` trên các nhánh lỗi/thành công. Giữ token ngoài lịch sử và log.
6. Dùng hai DOCTOR, một STAFF và một ADMIN tổng hợp. STAFF lấy bác sĩ thứ nhất qua GET assignees rồi chọn làm bác sĩ phụ trách. Bác sĩ thứ hai chưa thấy ca và nhận 404 khi gọi trực tiếp. Bác sĩ phụ trách cấp quyền qua PUT membership và kiểm GET danh sách thành viên. Bác sĩ thứ hai đọc được metadata, PDF và trích xuất, nhưng thao tác cấp quyền bị 404. Bác sĩ phụ trách DELETE membership, gọi lại DELETE vẫn 204, và yêu cầu tiếp theo của bác sĩ thứ hai không trả dữ liệu. Kiểm tương tự với tài khoản bị khóa, ADMIN và ca ngoài quyền. Dùng GET member-candidates trước khi cấp quyền. Kiểm dữ liệu tối thiểu, cursor, lọc ADMIN/tài khoản khóa và đích mất điều kiện giữa lookup và thao tác ghi. Kiểm phiên cũ sau khóa/đổi role, khôi phục bằng phiên mới và việc mở khóa sau khi thành viên đã bị thu hồi.

### T028 — User Acceptance

Khởi động PostgreSQL, Backend và Frontend theo các bước trên. Dùng ADMIN tổng hợp để tạo tài khoản DOCTOR và STAFF rồi đăng nhập riêng từng role.

1. Tạo ca bằng DOCTOR. Tạo ca khác bằng STAFF và chọn DOCTOR đang hoạt động làm bác sĩ phụ trách. Tải lại để đối chiếu danh sách, mã ca và metadata (FR-001, SC-001).
2. Bác sĩ phụ trách cấp rồi thu hồi quyền cho thành viên. Kiểm request mới bị từ chối sau thu hồi và ADMIN bị từ chối khi mở URL trực tiếp (FR-004, SC-003).
3. Upload [PDF hai trang](../../backend/app/modules/extraction/fixtures/synthetic_case_primary.pdf) và [PDF xoay/CropBox](../../backend/app/modules/extraction/fixtures/synthetic_case_rotated_crop.pdf) vào hai ca riêng. Xem lại PDF và thử upload lần hai (FR-002, FR-003, FR-005, SC-002).
4. Mở chi tiết để chạy Mock Extraction. Kiểm nhãn và năm nhóm, rồi chọn citation để đối chiếu vùng nguồn, đổi zoom, resize và chuyển ca (FR-006–FR-008, SC-004).
5. Upload một PDF tổng hợp hợp lệ ngoài manifest. Kiểm PDF vẫn xem được và kết quả báo không hỗ trợ. Khi có lỗi tạm thời, thử lại (FR-009, FR-010, SC-005, SC-006).
6. Xác nhận chỉ có dữ liệu tổng hợp và kết quả ghi nhãn Mock AI (FR-011, SC-007). Ghi revision và kết quả quan sát tại T028. Ma trận bên dưới truy vết kiểm thử tự động. Người dùng xác nhận nghiệm thu riêng.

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

Dùng bộ mẫu hợp lệ ở đúng giới hạn và một mẫu vượt đúng một byte. Rà bằng mắt nội dung tổng hợp và vùng nguồn kỳ vọng trước khi dùng fixture làm oracle. Với FR-004/SC-003, dùng ma trận quyền đã duyệt để kiểm cả danh sách và từng thao tác trực tiếp, gồm thu hồi quyền giữa hai yêu cầu, đọc citation và chạy lại mock. Với FR-005/FR-008/SC-004, kiểm bố cục desktop hai cột, vùng nguồn khi đổi độ phóng đại và kích thước, cùng trường hợp trang đích render lỗi rồi thử lại. PostgreSQL thật kiểm constraint và cạnh tranh. Fault injection kiểm commit thất bại trước và sau khi DB đã ghi. Khi kiểm phục hồi, ghi dữ liệu đầu vào, lệnh, trạng thái mong đợi, kết quả thực tế và lỗi còn mở.

## Lệnh kiểm thử và tích hợp CI

- Trong implementation, chạy test theo module vừa sửa. Khi lỗi, chạy lại test tái hiện và các regression liên quan sau khi sửa. Full regression chạy tại mốc nghiệm thu và CI bắt buộc.

- Backend từ `backend/`: `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked pytest`. Thêm kiểm hợp đồng giữa runtime và OpenAPI cho operation, auth, status, error và nội dung binary trong pytest. Dùng DB PostgreSQL cô lập và storage tạm khi fault injection.
- Frontend từ `frontend/`: `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run build`, `npm run test`, `npx playwright install chromium`, rồi `npm run test:e2e -- --grep 'medical record' --trace off` khi FastAPI và DB đang chạy. Gắn nhãn test E2E mới để CI chọn đúng lượt stack đang chạy, giữ lượt Foundation backend-stopped theo hướng dẫn gốc.
- Dùng workflow Foundation hiện có, giữ tất cả regression tests và kiểm log canary. Đặt storage vào thư mục tạm trên runner, tài khoản thử có che thông tin đăng nhập và tắt trace cho tình huống nhập mật khẩu. Chạy Playwright mới ở lượt backend đang chạy sau khi Frontend đã tích hợp. CI không nhận secret demo thật.
- Kết quả SC-001–SC-007 chỉ ghi vào bằng chứng nghiệm thu Web/Mock. KPI nghiên cứu dùng dữ liệu, điều kiện đo và quy trình trong PROJECT.md.
