# Quickstart: xác minh Telemedicine Consultation

## Chuẩn bị

Dùng fixture tổng hợp và backend/frontend PostgreSQL theo [Quickstart 005](../005-report-generation/quickstart.md). Tạo hai ca cùng dữ liệu khác nhau, bác sĩ phụ trách, hai DOCTOR member, STAFF member, ADMIN và người ngoài ca. Dùng một ca đủ nguồn và một nguồn đã thay. Dùng adapter Zoom giả lập cho luồng ứng dụng. Chuẩn bị live meeting riêng theo [Technical Spike](technical-spike.md) khi đủ điều kiện.

- PostgreSQL thử riêng trên baseline 0006. Chạy `docker compose up -d --wait db`. Dùng TEST_DATABASE_URL và private storage roots riêng theo quickstart 005.
- Backend trong `backend` sau khi có implementation: `uv sync --locked`, `uv run --locked alembic upgrade head`, `uv run --locked alembic current --check-heads`, `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked pytest -k "doctor_report or consultation"`. Tên/selector test là kế hoạch và cần đối chiếu lúc Tasks tạo test. Dùng `uv run --locked telemedicine-backend` cho real-stack.
- Frontend trong `frontend`: `npm ci`, `npm run lint`, `npm run format:check`, `npm run typecheck`, `npm run build`, `npm run test -- consultation`, `npm run test:e2e -- --grep consultation --trace off`. Bộ lọc feature chỉ áp dụng khi đã có frontend tests. Chạy kiểm tra ảnh hưởng 002–005 sau thay đổi liên quan. Full regression tại Final Required CI và acceptance.
- Trước Backend Completion Gate, parse [OpenAPI 3.1](contracts/telemedicine-consultation.openapi.json), resolve refs, đối chiếu schema runtime, tên operation và các response theo quyền. So sánh phiên bản/schema migration với [Data model](data-model.md). Kiểm upgrade từ 0006, downgrade trống, từ chối downgrade khi có dữ liệu/audit và re-upgrade.

| Gate | Thao tác | Bằng chứng mong đợi |
| --- | --- | --- |
| G1 — Review, A1.1–A1.2 | Hai bác sĩ mở đúng bản AI, mỗi người lưu nháp. Thử dùng ID người khác và chéo ca. Xác nhận, mở lịch sử, xuất PDF/JSON. | Bản AI bất biến, nháp riêng, sửa đổi có provenance bác sĩ, bằng chứng đúng. Bản xác nhận đúng nội dung và PDF đủ dấu. |
| G2 — Concurrent/stale, A1.3–A1.4 | Cùng nháp ở hai tab, hai người xác nhận cùng head, thay nguồn giữa capture/confirm, mất ACK commit và retry. | Chỉ một lượt thắng cho mỗi precondition. Bản cũ vẫn đọc theo quyền, stale được cảnh báo. Retry cùng mutation không nhân đôi. |
| G3 — Hội chẩn, A2.1/A3.1–A3.3 | Tạo cạnh tranh, re-pin khi PREPARING, bắt đầu, thử re-pin lại, lưu rồi kết thúc. Thử đóng thiếu kết quả, đóng tab, mất mạng và retry. | Một unfinished phiên mỗi ca. Báo cáo sau start giữ nguyên, lịch sử đúng. Kết thúc chỉ sau khi lưu kết quả thành công. |
| G4 — Quyền, A2.3–A2.4 | Kiểm trực tiếp từng operation theo D1–D6. Giả host, revoke giữa confirm/start/join/export, CSRF sai, đổi ca/phiên khi request chậm. | Từ chối đúng scope/role, không leaked state/credentials, không lưu hay phát tài nguyên sai quyền. Audit metadata tối thiểu. |
| G5 — Adapter và UI, A2.1–A2.4 | Real-stack E2E với adapter giả lập, fail join, fallback, resize, đổi ca, unmount. Unit test lỗi nhà cung cấp nếu kiến trúc dùng REST. | Quy trình nghiệp vụ chạy, callback cũ không rò qua scope mới, không tự suy trạng thái Zoom khi rời tab. |
| G6 — Live zoom | Chạy S1–S4 theo technical-spike.md, sau đó manual acceptance trên cấu hình đã chốt. | Bằng chứng tách riêng cho host/participant, camera, mic, video, screen share, cleanup, fallback, trạng thái và giới hạn revoke. |
| G7 — MT3 | Dùng protocol nghiên cứu đã duyệt, ghi mapping kịch bản, mốc tải xong và báo cáo sẵn sàng, môi trường, revision và kết quả. | Giữ chuẩn ≥29/30 và p95 ≤60 giây theo giới hạn hai trang và một ảnh, lưu đủ bản AI và bản xác nhận. Tách số liệu Mock và kết quả AI thật/chuyên gia. |

Ghi revision/tree, cấu hình và kết quả ở từng gate. Chuyển giao contract sau Backend Completion Gate, theo dõi independent review và Final Required CI riêng.
