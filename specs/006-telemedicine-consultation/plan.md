# Implementation Plan: Telemedicine Consultation

**Branch** — codex/update

**Date** — 2026-12-07

**Spec** — [Feature 006 đã chốt nghiệp vụ](spec.md)

**Baseline** — f5bf7714db39b2c6de79197a2e71eb65c5fa8aae, tree 8e27a8f02dd6bb333e38cb51dac66cae3aa2d0c2. Feature 005 COMPLETE, Alembic baseline 0006_report_audit.

**Trạng thái** — Thiết kế core hoàn tất để review. Thiết kế phụ thuộc Zoom tạm thời và chờ bằng chứng Spike. Chưa READY FOR TASKS.

## Summary

Mở rộng Modular Monolith bằng luồng nháp riêng theo tác giả, xác nhận bất biến có lịch sử và hội chẩn ghim đúng bản xác nhận. Telemedicine giữ trạng thái nghiệp vụ độc lập. Zoom Component View và Meeting Link phục vụ tham gia cuộc họp qua lớp tích hợp hẹp, với kiểu dữ liệu, cơ chế provisioning, host authorization và phiên bản SDK chỉ khóa sau Spike.

## Technical Context

| Mục | Baseline / quyết định |
| --- | --- |
| Backend | Python 3.12, uv, FastAPI, SQLAlchemy Core và PostgreSQL 17.9. Tái dùng guard 002, D1–D6, cách đọc nguồn/fingerprint và renderer của 005 khi phù hợp. |
| Frontend | React 19, TypeScript 5.9, Vite 8, Node 22.17.1/npm 10.9.2. Tái dùng CaseDetailPage, Design System, viewer và điều hướng bằng chứng 003–005. |
| Storage | PostgreSQL quản lý bản duyệt, phiên, kết quả và audit. PDF/X-quang tiếp tục ở storage riêng theo 003–004, chỉ lưu liên kết cùng ca. |
| Integrations | Zoom Web Meeting SDK Component View, fallback bằng Meeting Link. Chế độ internal và liên kết meeting tạo sẵn là hướng mặc định cần kiểm chứng. REST/OAuth, ZAK và quyền tài khoản còn phụ thuộc Spike. Thử npm strict trong scratch trả ERESOLVE vì SDK 6.10.5 khai báo React/React DOM 18.3.1 trong khi lockfile dự án ghim 19.3.1. Scratch dùng React/React DOM 18.3.1 đã qua cài đặt strict, TypeScript, Vite build và browser smoke cho createClient. Cần xác minh hướng tương thích production và kiểm live trước khi chốt pin hoặc thay dependency. |
| Testing | Pytest/PostgreSQL, Ruff, Vitest, Playwright, GitHub Actions. Dữ liệu tổng hợp và adapter Zoom giả lập trong CI. |
| Performance | Giữ điều kiện MT3 theo PROJECT. Ngoài đo nghiên cứu, ghi hiệu năng Mock riêng và gắn revision/môi trường. |
| Scope | Web + Mock AI. Một phiên chưa hoàn tất mỗi ca, nhiều phiên lịch sử. Không thêm hạ tầng phân tán cho nghiệp vụ này. |

## Constitution Check

| Nguyên tắc | Trước và sau thiết kế |
| --- | --- |
| I–IV, X | Giữ PROJECT, KPI, ba nhãn, nguồn Mock và vai trò hỗ trợ. Lưu bản AI nguyên vẹn, nội dung bác sĩ có tác giả, citation chỉ thừa kế cho nhận định còn nguyên căn cứ. Đánh giá phần mềm, Live Zoom, nghiên cứu và chuyên gia được ghi riêng. |
| V | Tái dùng D1–D6 và kho riêng. Hạn chế dữ liệu gửi Zoom, dùng fixture tổng hợp, không đưa secret/credential vào Git, log hoặc audit. Kiểm chứng giới hạn thu hồi ở Spike. |
| VI–VII | Chốt contract và parity tại Backend Completion Gate. Chỉ thực hiện task đã giao và Ready sau Tasks/Analyze. User duyệt phạm vi và reviewer độc lập cấp verdict. |
| VIII–IX | Mở rộng phần trực tiếp phụ thuộc 002–005. Tái sử dụng guard, transaction, viewer và renderer. Kiểm chứng phương án họp liên kết trước khi cân nhắc OAuth/REST hoặc thay đổi kiến trúc. |

Kết quả rà thiết kế core đáp ứng các nguyên tắc. Gate tích hợp Zoom còn phụ thuộc bằng chứng, không phải sai lệch constitution.

## Project Structure

### Documentation

- [spec.md](spec.md) và [requirements.md](checklists/requirements.md) lưu phạm vi và quyết định đã duyệt.
- [research.md](research.md), [technical-spike.md](technical-spike.md) ghi quyết định thiết kế và bằng chứng Zoom.
- [data-model.md](data-model.md), [OpenAPI](contracts/telemedicine-consultation.openapi.json) và [quickstart.md](quickstart.md) dùng để bàn giao thiết kế và nghiệm thu.

### Source Code

- Backend nghiệp vụ trong `backend/app/modules/`, tái sử dụng `cases`, `reports`, guard session và audit hiện hành. Migration theo sau 0006 trong `backend/migrations/versions/`. Kiểm tra trong `backend/tests/`.
- Frontend trong `frontend/src/features/`, tích hợp qua CaseDetailPage cùng các viewer nguồn và khu hội chẩn. Real-stack E2E ở `frontend/e2e/`. Vị trí tệp mới chi tiết để Tasks quyết định theo convention hiện có.

## Phase 0 — Research và Technical Spike

[Research](research.md) quyết định phần độc lập nhà cung cấp. [Technical Spike](technical-spike.md) là nguồn evidence cho version pin, account/license, internal/external, host, join, cleanup, fallback và privacy. Kết quả Live Zoom là điều kiện khóa thiết kế provisioning và cấu hình join chính thức. Nếu linked meeting không đạt, ghi use case thiếu và tác động của REST trước khi trình duyệt thay đổi liên quan quyền/chi phí.

## Phase 1 — Data, API và giao dịch

- **Draft** — Mỗi tác giả có một nháp trên một bản AI. Kiểm scope trước quyền thao tác, tài nguyên chéo ca dùng cùng lỗi như không tồn tại. Ghi có expected revision. Cho đọc lại khi xung đột; lấy server snapshot và gửi lại chủ động. Tái dùng nội dung nguồn, dựng bản duyệt xác định, giữ provenance khi sửa hoặc loại nhận định AI.
- **Confirm** — Tái kiểm session/role rồi khóa ca theo thứ tự hiện hành. Trong cùng transaction đối chiếu nháp, confirmed head kỳ vọng, report version hiện hành và fingerprint nguồn. Tạo bản bất biến, đổi head và ghi audit atomically. Hai xác nhận cùng head chỉ một thành công. AI regenerate không sửa bản xác nhận lịch sử. Export render ngoài đoạn giữ khóa, rồi tái kiểm projection/quyền trước khi phát tệp.
- **Consultation** — PREPARING → IN_PROGRESS → COMPLETED. Một unfinished/session per case được chặn ở tầng DB và có lỗi nghiệp vụ. Re-pin có chủ ý khi PREPARING và nguồn mới đã được xác nhận. Bắt đầu kiểm quyền chủ trì, phiên bản đã ghim và dữ kiện meeting theo phương án được duyệt. Sau bắt đầu, report pin bất biến. Hoàn tất ghi kết quả và chuyển trạng thái cùng transaction. Chủ trì mất quyền không kích hoạt chuyển quyền hoặc đổi trạng thái tự động.
- **Retry** — Mutations có precondition và khóa idempotency theo operation/tài nguyên/người gọi với digest payload. Kiểm quyền kể cả replay. Cùng khóa và payload trả lại kết quả đã commit, khác payload báo xung đột. Với unknown commit, đọc lại trên transaction mới bằng định danh/khóa cũ trước khi retry. Không tái phát credential tạm đã hết hạn theo cơ chế replay.
- **Zoom** — Endpoint cấp cấu hình bảo vệ như mutation, kiểm quyền cả nhúng và fallback, quyết định host từ actor/meeting ownership phía máy chủ. Không cấp join trước khi nghiệp vụ cho phép, hoặc cho STAFF. Tái kiểm quyền, trạng thái và liên kết trước phát kết quả nếu có I/O bên ngoài. Bất kỳ external side effect nào phải nằm ngoài DB transaction. Nếu REST được chọn, lưu intent/correlation trước khi gọi, đối chiếu external record khi mất phản hồi hoặc commit lỗi, không blind retry giai đoạn tạo. Trường hợp Zoom không hỗ trợ đối soát an toàn cần quy trình xử lý orphan/timeout và được duyệt trước implementation.
- **Contract** — OpenAPI 3.1 giữ quy ước path/case scope, lỗi 401/403/404/409 và validation theo 002–005, CSRF khi ghi/cấp quyền, no-store và audit metadata. Payload Zoom, cách gắn meeting và cấp quyền host còn provisional. [OpenAPI](contracts/telemedicine-consultation.openapi.json) · [Data model](data-model.md)

## Phase 1 — Frontend và xác minh

Editor hiển thị nguồn AI bất biến cạnh nội dung bác sĩ, có draft save, conflict, stale, confirm và lịch sử. Confirmed viewer và export hiển thị version/provenance. Workspace gồm preparation, panel cuộc họp, dữ liệu ca/ROI/báo cáo/checklist, ghi chú, kết quả và nút kết thúc. Khi SDK thiếu hỗ trợ, mở Meeting Link được cấp theo quyền với đường quay về ca. Loại bỏ callback cũ theo session, ca, report version, consultation ID, meeting lifecycle và operation identity. Release camera/mic khi unmount/đổi ca, xử lý quyền browser và lỗi an toàn. Giới hạn mobile/resize theo Spike.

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
- **Prerequisite còn mở** — tài khoản Zoom được cấp quyền, test meeting và credentials dev trong môi trường cô lập, cách giải quyết peer conflict có bằng chứng, S1–S4 có evidence, chốt các trường provisional và người dùng duyệt Plan. Chưa phát sinh quyết định nghiệp vụ mới. Chỉ trình duyệt thêm nếu phải dùng REST, quyền/giấy phép ngoài điều kiện prototype, hoặc thay phạm vi do Spike.
