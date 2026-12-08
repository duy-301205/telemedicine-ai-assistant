# Quickstart: xác minh Telemedicine Consultation

## Chuẩn bị

Dùng fixture tổng hợp và backend/frontend PostgreSQL theo [Quickstart 005](../005-report-generation/quickstart.md). Tạo hai ca cùng dữ liệu khác nhau, bác sĩ phụ trách, hai DOCTOR member, STAFF member, ADMIN và người ngoài ca. Dùng một ca đủ nguồn và một nguồn đã thay. Dùng adapter Zoom giả lập cho luồng ứng dụng. Dùng meeting nội bộ tạo sẵn theo [Technical Spike](technical-spike.md). Người dùng đã xác nhận consent, host start, participant join, media hai chiều, chia sẻ, leave/rejoin và fallback. Tái sử dụng các kết quả đó. Người dùng đã xác nhận cleanup live khi đổi ca/gỡ SDK. Giữ giới hạn security chưa kiểm riêng: credential/link đã cấp và participant đã vào Zoom. Kiểm riêng mobile fallback trên thiết bị mục tiêu tại acceptance vì thiết bị của lượt đã xác nhận chưa được ghi. PoC scratch có README, hai npm lockfile cô lập, backend loopback, template môi trường và smoke riêng. Chạy chế độ fake trước, rồi kiểm hình dạng cấu hình host/participant trước live. Ghi S1–S4 tách khỏi kết quả browser/JWT smoke.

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

### Checkpoint trước Tasks và dependency approval

- Candidate cũ chạy E2E trên PostgreSQL 17.12 không thay thế gate. Trên dependency revision chính thức (`3b51af95f742f80e8a46aaf2b03d9b4cc6eeac62`, tree `0b2027444943c9ef9f623d79182fb0dc611c916f`), chạy cục bộ qua PostgreSQL 17.9 ARM64 emulation đạt 9/12 Playwright online và 1/1 offline readiness. Khi chuyển sang Hosted Linux x64 CI (`ubuntu-24.04`, Run `47820272978`, PR #24) với PostgreSQL 17.9 pinned (`sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641`, Alembic `0006_report_audit`), toàn bộ suite đạt: Backend **777/777 pytest**, Frontend `npm ci` + lint/format/typecheck/build + **106/106 Vitest**, Playwright **12/12 online + 1/1 offline readiness (13/13 PASS)**. Gate trước Tasks đã **PASS**. Ghi chú: Run này là Dependency Regression Gate, không thay thế Final Required CI của Feature 006.
- S1–S4 meeting nội bộ đã đóng theo [technical-spike.md](technical-spike.md). Production confidential OAuth/identity binding còn là checkpoint riêng. A2.1/A2.2 yêu cầu desktop media, chia sẻ và link fallback; acceptance giữ giới hạn quyền Zoom đã cấp.
- Zoom panel overflow là lỗi layout cần khắc phục trong Frontend. Kiểm lại container, controls và horizontal scroll trong acceptance. CI dùng adapter giả lập, bằng chứng Zoom live lưu riêng.

### Checkpoint OAuth confidential và identity binding

1. Trong General App Development dùng cho môi trường HTTPS, giữ scope user:read:zak và thêm user:read:user. Lưu cùng URL đầy đủ `https://<test-host>/api/medical-record/consultations/zoom-oauth/callback` vào OAuth Redirect URL và allow list của confidential client. Dùng host/room tổng hợp nội bộ đã được registry phía server xác minh. Giữ Client Secret phía backend. [Zoom OAuth](https://developers.zoom.us/docs/integrations/oauth/) · [Zoom granular scopes](https://developers.zoom.us/docs/integrations/oauth-scopes-granular/)
2. Chạy targeted adapter tests với provider giả cho state dùng một lần, callback cookie/session, mismatch Zoom user/account, room revision đổi, revoke giữa các bước, host ZAK expiry, redaction và participant không nhận ZAK. Kiểm network I/O nằm ngoài lock DB. Kiểm frontend xử lý ZOOM_HOST_AUTH_REQUIRED và logout.
3. Trước khi nghiệm thu Zoom production, chạy một luồng confidential HTTPS thật bằng Zoom user đã bind, rồi thử identity không khớp. Chứng minh backend đọc GET /users/me, so đúng user/account, chỉ lấy ZAK của đúng identity, và participant vẫn không nhận ZAK. Ghi kết quả đã khử dữ liệu, chỉ dùng môi trường thử. Bằng chứng PKCE hiện có vẫn thuộc Spike, không thay thế phép thử này.
### Cấu hình Zoom backend cho T021

**OAuth trong Playwright T016.** Chạy backend cô lập với `ZOOM_ADAPTER_MODE=mock`
và dữ liệu tổng hợp. Với `BrowserContext` của test, đăng ký interception cho
`https://zoom.us/oauth/authorize?*` trước khi nhấn nút ủy quyền. Kiểm tra mock
client ID, lấy `state` từ URL và trả redirect đến callback đã cấu hình với
`state` và code tổng hợp của mock fixture. Trình duyệt phải gửi cookie callback
thật và backend phải chạy các kiểm tra quyền, state và identity bình thường.
Chặn các request Zoom bên ngoài khác trong bài test OAuth. Bỏ interception khi
kết thúc context. Luồng live dùng cấu hình HTTPS và không dùng interception.

- Đặt `ZOOM_OAUTH_CLIENT_ID`, `ZOOM_OAUTH_CLIENT_SECRET`, `ZOOM_SDK_CLIENT_ID` và `ZOOM_SDK_CLIENT_SECRET` trong môi trường backend.
- Đăng ký `ZOOM_OAUTH_REDIRECT_URI` bằng URL HTTPS công khai của ứng dụng với path `/api/medical-record/consultations/zoom-oauth/callback`. Cấu hình reverse proxy để bỏ query khỏi access log của callback.
- `ZOOM_ROOM_REGISTRY_JSON` là JSON object ánh xạ alias sang `doctorId` (UUID Telemedicine), `meetingNumber` (chuỗi chữ số), `accountId`, `hostUserId` và `passcode`. Chỉ cấu hình phòng Zoom tạo sẵn và xác minh chủ sở hữu trước khi gắn alias.
- Cấp scope `user:read:user` và `user:read:zak`. Consent và grant ZAK dùng RAM của một worker, có hạn tối đa 5 phút. Restart yêu cầu consent lại. Thu hồi quyền chặn cấp credential mới. Zoom quản lý người đã tham gia và liên kết đã phát.

### Bàn giao T013–T016

- Dùng [OpenAPI Feature 006](contracts/telemedicine-consultation.openapi.json) cho typed client. API dưới `/api/medical-record`: 6 operation báo cáo bác sĩ và export, 7 operation lifecycle và 3 operation Zoom. Khởi động backend và migrate theo phần Chuẩn bị.
- Dùng bearer Telemedicine và gửi đúng Origin cùng `X-CSRF-Protection: 1` cho mutation. Gửi UUID `Idempotency-Key` theo contract, dùng lại cùng key và payload khi retry. Khi gặp 409 hoặc commit chưa rõ, đọc lại workspace trước khi tiếp tục. Dùng cursor exclusive của lịch sử và tải PDF/JSON qua authenticated blob.
- Chỉ hiển thị thao tác theo quyền và trạng thái do API trả. Báo cáo ghim giữ nguyên sau khi bắt đầu. Rời Zoom hoặc unmount SDK không thay đổi trạng thái hội chẩn.
- Dùng đúng union host, participant và link. Xử lý `ZOOM_HOST_AUTH_REQUIRED` bằng luồng consent và không lưu credential trong frontend. Dùng interception mock ở trên cho T016. Live Confidential HTTPS và mobile fallback tiếp tục theo T021–T022.
