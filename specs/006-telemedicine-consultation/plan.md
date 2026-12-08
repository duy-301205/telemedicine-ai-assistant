# Implementation Plan: Telemedicine Consultation

**Branch** — codex/update

**Date** — 2026-12-07

**Spec** — [Feature 006 đã chốt nghiệp vụ](spec.md)

**Baseline** — f5bf7714db39b2c6de79197a2e71eb65c5fa8aae, tree 8e27a8f02dd6bb333e38cb51dac66cae3aa2d0c2. Feature 005 COMPLETE, Alembic baseline 0006_report_audit.

**Trạng thái** — Spike S1–S4 đã đóng trong phạm vi meeting nội bộ. Dependency được phê duyệt. Dependency Regression Gate trên Hosted Linux x64 CI (Run `47820272978`, PostgreSQL 17.9 pinned) đã **PASS**. Thiết kế đã chốt để lập `tasks.md` và chạy Analyze. Production OAuth và identity binding có điều kiện kiểm chứng riêng trước release.

## Summary

Mở rộng Modular Monolith bằng luồng nháp riêng theo tác giả, xác nhận bất biến có lịch sử và hội chẩn ghim đúng bản xác nhận. Telemedicine giữ trạng thái nghiệp vụ độc lập. Zoom Component View và Meeting Link phục vụ tham gia cuộc họp qua lớp tích hợp hẹp cho linked meeting nội bộ tạo sẵn, xác thực host riêng và cấp SDK JWT từ backend.

## Technical Context

| Mục | Baseline / quyết định |
| --- | --- |
| Backend | Python 3.12, uv, FastAPI, SQLAlchemy Core và PostgreSQL 17.9. Tái dùng guard 002, D1–D6, cách đọc nguồn/fingerprint và renderer của 005 khi phù hợp. |
| Frontend | React/DOM 18.3.1, @types/react 18.3.32, @types/react-dom 18.3.7 và Zoom SDK 6.10.5 pin chính xác đã được người dùng duyệt. TypeScript 5.9, Vite 8, Node 22.17.1/npm 10.9.2. Tái dùng CaseDetailPage, Design System, viewer và điều hướng bằng chứng 003–005. |
| Storage | PostgreSQL quản lý bản duyệt, phiên, kết quả và audit. PDF/X-quang tiếp tục ở storage riêng theo 003–004, chỉ lưu liên kết cùng ca. |
| Integrations | ZoomMtgEmbedded Component View lazy-loaded trong một React runtime; Meeting Link fallback. Meeting tạo sẵn trong cùng Zoom account, gắn bằng alias registry server. Dùng OAuth để lấy ZAK host. Phạm vi chưa cần REST tạo meeting. |
| Testing | Pytest/PostgreSQL, Ruff, Vitest, Playwright, GitHub Actions. Dữ liệu tổng hợp và adapter Zoom giả lập trong CI. |
| Performance | Giữ điều kiện MT3 theo PROJECT. Ngoài đo nghiên cứu, ghi hiệu năng Mock riêng và gắn revision/môi trường. |
| Scope | Web + Mock AI. Một phiên chưa hoàn tất mỗi ca, nhiều phiên lịch sử. Không thêm hạ tầng phân tán cho nghiệp vụ này. |

## Constitution Check

| Nguyên tắc | Trước và sau thiết kế |
| --- | --- |
| I–IV, X | Giữ PROJECT, KPI, ba nhãn, nguồn Mock và vai trò hỗ trợ. Lưu bản AI nguyên vẹn, nội dung bác sĩ có tác giả, citation chỉ thừa kế cho nhận định còn nguyên căn cứ. Đánh giá phần mềm, Live Zoom, nghiên cứu và chuyên gia được ghi riêng. |
| V | Tái dùng D1–D6 và kho riêng. Hạn chế dữ liệu gửi Zoom, dùng fixture tổng hợp, không đưa secret/credential vào Git, log hoặc audit. Spike đã ghi nhận giới hạn thu hồi với credential/link đã cấp và người đã vào Zoom. |
| VI–VII | Chốt contract và parity tại Backend Completion Gate. Chỉ thực hiện task đã giao và Ready sau Tasks/Analyze. User duyệt phạm vi và reviewer độc lập cấp verdict. |
| VIII–IX | Mở rộng phần trực tiếp phụ thuộc 002–005. Tái sử dụng guard, transaction, viewer và renderer. Kiểm chứng phương án họp liên kết trước khi cân nhắc OAuth/REST hoặc thay đổi kiến trúc. |

Thiết kế core và S1–S4 của meeting nội bộ đáp ứng các nguyên tắc theo bằng chứng đã ghi. Production confidential OAuth và identity binding vẫn là checkpoint tích hợp riêng, không phải sai lệch constitution.

## Project Structure

### Documentation

- [spec.md](spec.md) và [requirements.md](checklists/requirements.md) lưu phạm vi và quyết định đã duyệt.
- [research.md](research.md), [technical-spike.md](technical-spike.md) ghi quyết định thiết kế và bằng chứng Zoom.
- [data-model.md](data-model.md), [OpenAPI](contracts/telemedicine-consultation.openapi.json) và [quickstart.md](quickstart.md) dùng để bàn giao thiết kế và nghiệm thu.

### Source Code

- Backend nghiệp vụ trong `backend/app/modules/`, tái sử dụng `cases`, `reports`, guard session và audit hiện hành. Migration theo sau 0006 trong `backend/migrations/versions/`. Kiểm tra trong `backend/tests/`.
- Frontend trong `frontend/src/features/`, tích hợp qua CaseDetailPage cùng các viewer nguồn và khu hội chẩn. Real-stack E2E ở `frontend/e2e/`. Vị trí tệp mới chi tiết để Tasks quyết định theo convention hiện có.

## Phase 0 — Research và Technical Spike

[Research](research.md) quyết định phần độc lập nhà cung cấp. [Technical Spike](technical-spike.md) là nguồn evidence cho version pin, account/license, internal/external, host, join, cleanup, fallback và privacy. S1–S4 của linked meeting nội bộ đã đóng theo bằng chứng live và xác nhận người dùng. Giữ giới hạn của credential đã phát và người đã vào Zoom. Production OAuth trên HTTPS và scope nhận diện host vẫn cần kiểm; không suy ra từ loopback PKCE của scratch.

## Phase 1 — Data, API và giao dịch

- **Draft** — Mỗi tác giả có một nháp trên một bản AI. Kiểm scope trước quyền thao tác, tài nguyên chéo ca dùng cùng lỗi như không tồn tại. Ghi có expected revision. Cho đọc lại khi xung đột; lấy server snapshot và gửi lại chủ động. Tái dùng nội dung nguồn, dựng bản duyệt xác định, giữ provenance khi sửa hoặc loại nhận định AI.
- **Confirm** — Tái kiểm session/role rồi khóa ca theo thứ tự hiện hành. Trong cùng transaction đối chiếu nháp, confirmed head kỳ vọng, report version hiện hành và fingerprint nguồn. Tạo bản bất biến, đổi head và ghi audit atomically. Hai xác nhận cùng head chỉ một thành công. AI regenerate không sửa bản xác nhận lịch sử. Export render ngoài đoạn giữ khóa, rồi tái kiểm projection/quyền trước khi phát tệp.
- **Consultation** — PREPARING → IN_PROGRESS → COMPLETED. Một unfinished/session per case được chặn ở tầng DB và có lỗi nghiệp vụ. Re-pin có chủ ý khi PREPARING và nguồn mới đã được xác nhận. Bắt đầu kiểm quyền chủ trì, phiên bản đã ghim và dữ kiện meeting theo phương án được duyệt. Sau bắt đầu, report pin bất biến. Hoàn tất ghi kết quả và chuyển trạng thái cùng transaction. Chủ trì mất quyền không kích hoạt chuyển quyền hoặc đổi trạng thái tự động.
- **Retry** — Mutations có precondition và khóa idempotency theo operation/tài nguyên/người gọi với digest payload. Kiểm quyền kể cả replay. Cùng khóa và payload trả lại kết quả đã commit, khác payload báo xung đột. Với unknown commit, đọc lại trên transaction mới bằng định danh/khóa cũ trước khi retry. Không tái phát credential tạm đã hết hạn theo cơ chế replay.
- **Zoom room** — Vận hành xác minh trước room nội bộ và own host, cấu hình alias, room ID, Zoom account/host IDs, mapping Telemedicine doctor, revision cấu hình và passcode phía server. PUT preparation chỉ nhận alias, khóa sau start. Metadata đọc chỉ có trạng thái, không phát link hoặc credential. Fallback dùng HTTPS participant link đúng room, bỏ query/fragment. Host quản lý fallback bằng phiên Zoom đã đăng nhập.
- **Host authorization** — Dùng Authorization Code của confidential General app trên public HTTPS origin đã cấp phép. Luồng PKCE loopback scratch chứng minh consent, không dùng .env role hoặc guard local làm xác thực production. POST consent kiểm bearer/session, D1–D6 và Origin/CSRF, tạo state một lần, cookie callback HttpOnly/Secure/SameSite=Lax. Callback GET xác minh cookie và session đã liên kết với state, không kỳ vọng browser mang bearer header. Bind actor/ca/phiên/meeting/config revision; tái kiểm trước và sau các cuộc gọi ngoài DB transaction. Redirect nội bộ cố định từ state, query OAuth bị redact tại proxy và app. Trình duyệt điều hướng cấp cao từ URL server dựng, không dùng form redirect cross-origin.
- **Credentials** — Telemedicine JWT cấp quyền ứng dụng. OAuth access token dùng ở backend để kiểm danh tính qua GET /users/me (scope user:read:user đã xác minh từ tài liệu hiện hành, cần cấp trên app dev phù hợp) và lấy ZAK qua GET /users/me/zak (scope user:read:zak). So Zoom user/account với binding do vận hành xác minh trước khi lấy ZAK. Bỏ access/refresh token sau use case. Grant ZAK lưu RAM ngắn hạn theo session/actor/room, hết hạn hoặc bị vô hiệu hóa khi mất quyền/đổi room/restart; dùng một backend worker cho prototype cho tới khi có cơ chế ephemeral store được duyệt. SDK JWT server ký theo room và role; host role 1 nhận ZAK còn hiệu lực, participant role 0 không nhận ZAK. Issue theo từng lượt, no-store và không replay. Trả mã ZOOM_HOST_AUTH_REQUIRED khi hết hạn, hướng dẫn consent lại. Không gửi PHI tự động. Quyền thu hồi chỉ chặn phát mới tại Telemedicine; quyền đã cấp và người đã join còn phụ thuộc Zoom, không tự tuyên bố cưỡng chế.
- **Contract** — OpenAPI 3.1 mô tả binding, embedded host/participant, link fallback và hai operation khởi tạo OAuth/callback. Bản chốt thiết kế. Kiểm chứng OAuth production trên HTTPS và identity binding là điều kiện nghiệm thu tích hợp Zoom. Tái kiểm quyền/phiên và audit chỉ metadata. [OpenAPI](contracts/telemedicine-consultation.openapi.json) · [Data model](data-model.md)

## Phase 1 — Frontend và xác minh

Editor hiển thị nguồn AI bất biến cạnh nội dung bác sĩ, có draft save, conflict, stale, confirm và lịch sử. Confirmed viewer và export hiển thị version/provenance. Workspace gồm preparation, panel cuộc họp, dữ liệu ca/ROI/báo cáo/checklist, ghi chú, kết quả và nút kết thúc. Khi SDK thiếu hỗ trợ, mở Meeting Link được cấp theo quyền với đường quay về ca. Loại bỏ callback cũ theo session, ca, report version, consultation ID, meeting lifecycle và operation identity. Release camera/mic khi unmount/đổi ca, xử lý quyền browser và lỗi an toàn. Live Spike ghi nhận horizontal overflow và panel tràn container. Trong Frontend planning, giới hạn panel theo chiều rộng workspace, cho grid/flex co bằng min-width: 0, đo kích thước container để resize SDK và chuyển bố cục ở breakpoint hẹp. Acceptance trên desktop và viewport hẹp phải kiểm không có horizontal scroll ngoài ý muốn và các Zoom controls nằm trong panel hoặc có đường mở fallback rõ ràng. Component View hướng desktop; trên mobile dùng Meeting Link. Kiểm StrictMode, leave/destroy, unmount/remount, đổi ca và logout. Phải giải phóng thiết bị, bỏ trạng thái SDK cũ và giữ các viewer, Design System hoạt động. Đóng tab Zoom không tự động chuyển trạng thái nghiệp vụ hội chẩn. Gate áp dụng dependency chạy full frontend trên PostgreSQL 17.9. Required hosted CI vẫn bắt buộc tại mốc nghiệm thu.

| Trace | Bằng chứng dự kiến |
| --- | --- |
| FR-001–004, A1.1–A1.4, SC-001 | Pytest ownership, phiên bản, nguồn stale, xung đột nhiều tab/hai bác sĩ, export PDF/JSON và quyền bị mất giữa render. Vitest editor và history. |
| FR-005/008, A2.1/A3.1–A3.3, SC-004 | PostgreSQL constraints, duplicate create, lifecycle, retry/unknown commit, outcome atomic, audit. Real-stack E2E dữ liệu tổng hợp với adapter giả lập. |
| FR-006–007, NFR-002/004, A2.1–A2.4, SC-003 | Adapter tests cho quyền host và lỗi; frontend test lifecycle, cleanup và permission; Spike live S1–S4 và manual acceptance live ghi riêng. |
| NFR-001/003, SC-002 | D1–D6 theo từng operation, CSRF, lỗi ẩn tài nguyên, chống giả mạo role, revoke trước confirm/start/join/export, log/audit tối thiểu. |
| SC-005 | Nghiên cứu trên 30 kịch bản theo phương pháp đã chốt, ≥29/30, p95 ≤60 giây kể từ tải xong tối đa hai trang hồ sơ và một ảnh. Giữ riêng bằng chứng Mock, AI thật và chuyên gia. |

Backend Completion Gate yêu cầu migration upgrade/downgrade, constraint và concurrency tests, authorization, audit, OpenAPI runtime parity, bản xuất đúng tiếng Việt, adapter giả lập và evidence revision/tree. Handoff phải ghi rõ phần Zoom đã khóa, contract và reproduction bằng dữ liệu tổng hợp. Sau Frontend, independent review → remediation/affected regression → final Required CI/full regression → acceptance của người dùng. [Quickstart](quickstart.md)

## Phân công và gate trước Tasks

- **Codex khoảng 50% effort** — DB/migration, contract, transaction, case/session authorization, backend core, phần server Zoom, CI và bàn giao gate.
- **Antigravity khoảng 50% effort** — Batch backend phù hợp là test/renderer PDF/JSON và adapter fixture dưới contract Codex, sau đó editor, workspace, tích hợp Zoom frontend, Vitest và Playwright. Điều chỉnh effort tại Tasks khi biết phạm vi Zoom. Frontend production bắt đầu sau Backend Completion Gate. PoC scratch thuộc Spike.
- **Gate trước Tasks** — Spike nội bộ đã đóng và dependency đã duyệt. Chỉ chạy Tasks sau khi full frontend regression trên PostgreSQL 17.9 đạt. Xác nhận production OAuth confidential và scope/identity thật là checkpoint tích hợp trước release, cần task và bằng chứng riêng. Không dùng kết quả PKCE để gắn PASS cho checkpoint này.
