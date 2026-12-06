# Quickstart: xác minh Feature 005 sau triển khai

Dùng dữ liệu tổng hợp và quyền theo ca. Theo [setup 003](../003-medical-record/quickstart.md) và [setup 004](../004-xray-management/quickstart.md), chạy `docker compose up -d --wait db`. Chuẩn bị DATABASE_URL, TEST_DATABASE_URL và hai private storage roots riêng, qua cấu hình thử hiện hành. Dùng ca có đủ nguồn, chỉ PDF, chỉ X-quang, và ca chưa có kết quả hợp lệ. Chuẩn bị DOCTOR phụ trách, DOCTOR member, STAFF member, người ngoài ca và ADMIN.

- Backend trong `backend`: `uv sync --locked`, `uv run --locked alembic upgrade head`, `uv run --locked alembic current --check-heads`, `uv run --locked telemedicine-backend`. Kiểm migration trên DB thử riêng, gồm downgrade an toàn.
- Targeted backend: `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked pytest -k report`. Các test report được tạo trong pha triển khai. Dùng `uv run --locked pytest -ra` cho full regression.
- Frontend trong `frontend`: `npm ci`, `npm run dev`, `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run build`, `npm run test -- report`. Chạy `npm run test` cho full regression.
- E2E: `npx playwright install chromium`, sau đó `npm run test:e2e -- --grep report --trace off` với stack thật. Full regression dùng Required CI hiện hành, gồm readiness backend-on/off. Chạy các bộ lọc report sau khi đã có test tương ứng.

| ID | Thao tác kiểm thử | Kết quả mong đợi |
| --- | --- | --- |
| G1 | Mở ca đủ nguồn, chỉ một nguồn và ca không có nguồn hợp lệ. Dùng cả no_fixture, failed và valid thiếu trường. | Cùng ca, mỗi nhận định mở đúng nguồn, checklist phản ánh khoảng trống, ca chưa đủ điều kiện không tạo. SC-001 |
| G2 | Hai kết nối tạo đồng thời. Thay ảnh trước phân tích hoặc hoàn tất retry giữa capture/publish. Chọn lại snapshot lịch sử khi trùng. Mô phỏng mất ACK commit và đọc lại workspace trước khi quyết định retry. | Một bản cho cùng input, stale 409 khi cần, pointer nguyên vẹn khi rollback, bản cũ bất biến. Retry cùng request sau khi commit không tạo bản trùng. SC-003 |
| G3 | Kiểm từng quyền, thử truy cập trực tiếp ID chéo ca, revoke khi đang tạo hoặc render, CSRF sai. | Quyền đúng, 404 ngoài ca, 403 thao tác trái role sau scope, không phát bản/tệp trái quyền. Log chỉ metadata. SC-002 |
| G4 | Xuất PDF trên hai trang với dấu tiếng Việt và JSON của cùng bản, kiểm cả bản lịch sử. | Chữ đọc được, đúng nội dung, version, timestamp, provenance và warning. No-store, attachment riêng tư. SC-004 |
| G5 | Chuyển ca, đổi bản đang xem, đăng xuất khi request chưa về. Dùng 390 px và desktop, mở citation/ROI cũ và mới. | Trạng thái theo đúng phiên, ca, bản và thao tác. Link chỉ mở đúng evidence còn truy cập. SC-005 |
| G6 | Lặp tạo trên bộ ca tổng hợp sau khi nguồn sẵn sàng. | Ghi dữ liệu thử, số lượt, môi trường, mốc yêu cầu → bản đọc được và p95. Đây là SC-006 Web + Mock, tách điều kiện đo MT3. |

Ghi revision/tree, lệnh và kết quả cho Backend Completion Gate. Sau khi gate đạt, chốt contract trước frontend. Final acceptance cần full regression, Required CI, Independent Review và xác nhận người dùng. Đối chiếu [OpenAPI](contracts/report-generation.openapi.json) và [mô hình](data-model.md) khi kiểm kết quả.
