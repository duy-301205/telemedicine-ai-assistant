# Implementation Plan: Report Generation

**Branch** `codex/update` · **Date** 2026-12-06 · [Specification](spec.md)

## Summary

Tổng hợp kết quả hồ sơ và X-quang cùng ca thành bản sơ bộ Mock có căn cứ, checklist và lịch sử bất biến. DOCTOR đủ quyền có thể tạo, chủ động tạo lại và xuất PDF/JSON. STAFF đủ quyền chỉ đọc. Feature 006 phụ trách chỉnh sửa, xác nhận và Zoom.

## Technical Context

- Backend Python 3.12, FastAPI single-worker, SQLAlchemy/Alembic, PostgreSQL 17.9. Frontend React/TypeScript/Vite. Giữ cùng origin và quy ước phiên/CSRF của 002.
- Module mới trong Modular Monolith. Dùng auth, audit, khóa ca, private storage và source models của 002–004. PostgreSQL giữ snapshot và báo cáo, xuất theo yêu cầu. Không thêm worker, queue, dịch vụ hoặc kho tệp công khai.
- ReportLab Platypus với Noto Sans TTF cho tiếng Việt. [Quyết định và cách xác minh](research.md#xuất-pdf-và-json)
- Windows cho phát triển, Linux cho CI. Pytest + PostgreSQL, Ruff, Vitest, TypeScript, ESLint, Prettier và Playwright real-stack.
- Chỉ dùng dữ liệu tổng hợp. Ghi p95 của riêng thao tác tạo báo cáo theo SC-006, gồm cả thời gian quan sát từ yêu cầu đến bản đọc được. MT1–MT3 giữ đúng điều kiện PROJECT. Mục tiêu p95 end-to-end và đánh giá chuyên gia thuộc quy trình nghiên cứu.

## Constitution Check

Trước nghiên cứu và sau thiết kế, đối chiếu I–X. Phạm vi và KPI giữ theo PROJECT. Bản Mock giữ căn cứ cho mỗi nhận định, hiển thị trạng thái thiếu và giới hạn sử dụng. Quyền, xuất dữ liệu và audit dùng quy ước 002–004. Thiết kế và contract nằm trong phạm vi đã duyệt, với backend gate, nghiệm thu bằng chứng thật và review độc lập. Không có ngoại lệ cần ghi vào Complexity Tracking.

## Project Structure

- Thiết kế tại [research.md](research.md), [data-model.md](data-model.md), [OpenAPI](contracts/report-generation.openapi.json), [quickstart.md](quickstart.md).
- Backend dự kiến `backend/app/modules/reports/` gồm router/schema, projection nguồn, generator thuần, service giao dịch, bộ dựng bản xuất. Thêm models trong `backend/app/db/`, migration sau 0004, đăng ký router và mở rộng audit tại module hiện hành. Tests tại `backend/tests/`.
- Frontend dự kiến `frontend/src/features/reports/`, gắn vào `CaseDetailPage` và dùng tokens, tab, trạng thái và viewer hiện có. E2E tại `frontend/e2e/`.

## Backend design

1. Readiness chiếu trạng thái hai nguồn hiện tại theo ca, không chạy extraction/analysis và không gọi đường đọc 004 có side effect recovery. Đọc trạng thái hiện hành và report pointer trong một lát cắt nhất quán.
2. Lấy snapshot ngắn dưới khóa 002 rồi khóa ca, xác minh DOCTOR và điều kiện thao tác. Sao chép DTO tối thiểu từ kết quả đã commit. Generator thuần chạy ngoài khóa. Xuất bản trong giao dịch mới theo cùng thứ tự khóa, tái xác minh quyền, tập nguồn, generator và report hiện hành.
3. Nếu nguồn hoặc bộ tạo đổi, trả 409. Nếu bản hiện hành đã là bản đích của cùng snapshot và bộ tạo, trả bản đó sau khi kiểm nguồn hiện tại. Nếu bản hiện hành đã đổi sang bản khác, trả 409. Tái sử dụng bản lịch sử phù hợp, hoặc tạo bản mới một lần theo unique key, rồi cập nhật pointer và audit trong cùng giao dịch. Xem [mô hình và protocol](data-model.md#protocol-công-bố).
4. Read dựng projection riêng tư với trạng thái mở nguồn hiện tại. So sánh fingerprint nguồn để báo stale. Link về citation/ROI chỉ dùng định danh gốc và kiểm quyền theo 003/004. Lịch sử giữ căn cứ và nội dung đã công bố. Không khôi phục bytes ảnh bị thay.
5. Export hai định dạng từ cùng projection của bản đã chọn. Render ngoài khóa và kiểm lại quyền/phạm vi nguồn ngay trước trả tệp. Nếu projection an toàn đã đổi, từ chối và yêu cầu tải lại. Audit thành công trước phát hành attachment. Không lưu file xuất hoặc URL dài hạn.

## API

| Operation | Vai trò có quyền trên ca | Hành vi |
| --- | --- | --- |
| GET /reports | DOCTOR, STAFF | Readiness, source token, generator và bản hiện hành nếu có |
| POST /reports | DOCTOR | Tạo hoặc tạo lại chủ động với source token và expected current ID, trả 201 bản mới hoặc 200 bản dùng lại |
| GET /reports/history | DOCTOR, STAFF | Lịch sử phân trang, mới trước |
| GET /reports/{reportId} | DOCTOR, STAFF | Phiên bản bất biến cùng trạng thái volatile |
| GET /reports/{reportId}/export/{format} | DOCTOR | Attachment PDF hoặc JSON |

Tất cả path có prefix `/api/medical-record/cases/{caseId}`. Dùng bearer cùng quy ước Origin/CSRF cho POST, 404 thống nhất với sai quan hệ hoặc ngoài phạm vi, 403 thiếu quyền thao tác trên ca đã thấy, 409 cho xung đột, no-store trên mọi phản hồi. Hợp đồng là nguồn chi tiết cho lỗi, payload và trạng thái.

## Frontend design

- Tab **Báo cáo hội chẩn** hiển thị readiness, nút tạo/tạo lại theo quyền, báo cáo dạng tài liệu, mục thiếu, checklist, lịch sử, stale warning và xuất PDF/JSON qua request xác thực. Không tự tạo khi mount.
- Chọn bản lịch sử giữ rõ bản hiện hành và bản đang xem. Điều hướng PDF theo document ID, trang và vùng nguồn. Điều hướng ROI theo image ID, attempt ID và ROI ID, giữ transform của viewer 004. Chỉ chuyển tab khi kiểm được đúng nguồn; nếu mất quyền hoặc không còn nguồn thì hiển thị trạng thái an toàn.
- Cách ly request theo session, case ID, report ID và operation. Hủy hoặc bỏ qua phản hồi cũ, đồng thời xóa state và URL blob khi chuyển ngữ cảnh, mất quyền hay đăng xuất. Xử lý loading, empty, failure, conflict và access denied. Tab và viewer phải thao tác được bằng bàn phím tại desktop và 390 px.

## Testing Strategy and Backend Completion Gate

| Phạm vi | Bằng chứng cần có |
| --- | --- |
| Generator và grounding | Unit tests đủ trạng thái nguồn và năm nhóm, cùng input cho cùng content, mọi nhận định có evidence và không suy diễn. SC-001 |
| DB, lifecycle, concurrency | PostgreSQL thật với hai kết nối, retry/finalize, thay ảnh chưa phân tích, stale token, duplicate, reselect history, rollback audit và migration. SC-002–003 |
| Quyền và export | Ma trận DOCTOR/STAFF/ADMIN, sai ca, revoke trong generate/export, no-store/CSRF, PDF trên hai trang tiếng Việt và đối chiếu JSON, không lộ dữ liệu/log. SC-002–004 |
| Frontend và E2E | Vitest cho async isolation, role, citation/ROI, lịch sử và Blob; Playwright real-stack tại desktop/390 px, G1–G6 trong quickstart. SC-005–006 |

**Gate bắt buộc trước frontend**: migration và constraints, generator/source lifecycle, API/auth/audit, PDF/JSON và contract đã tích hợp; targeted backend pytest trên PostgreSQL, Ruff và kiểm OpenAPI cùng fixture đạt; Codex ghi revision, lệnh, kết quả và chốt contract với Antigravity. Backend tasks độc lập phải hợp nhất trước gate. Khi triển khai chạy targeted tests; final acceptance chạy full regression, Required CI và Independent Review, ghi riêng số đo Web + Mock.

## Agent allocation

| Agent | Nhóm việc | Effort dự kiến |
| --- | --- | --- |
| Codex | DB/migration, khóa và versioning, auth/audit, API/contract, tests tích hợp và CI | 5 phần |
| Antigravity | Generator/checklist, bộ dựng PDF/JSON và tests tương ứng theo contract. Sau backend gate thực hiện workspace, Vitest và Playwright | 5 phần |

Chia theo effort tương đối. Codex chịu trách nhiệm Backend và contract. Antigravity đóng góp generator và renderer theo DTO đã chốt, dưới review của Codex, rồi chủ trì Frontend sau gate. Các batch chạy tuần tự trên cùng working tree theo tasks.md. Reviewer kiểm độc lập.
