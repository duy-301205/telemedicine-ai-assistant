# Implementation Plan — 004 X-ray Management

**Nhánh** — codex/update | **Ngày** — 2026-12-06 | **Spec** — [004](spec.md)
**Trạng thái** — Thiết kế để review trước khi tạo tasks. Baseline Feature 003 đã nghiệm thu ở 986d5fa.

## Summary

Thêm một ảnh hiện hành mỗi ca, replace có điều kiện trước khi bắt đầu phân tích, và luồng Mock ba nhãn trong workspace. Thiết kế dùng ID bất biến cho từng nội dung, khóa ca chung với 003 và hai giao dịch ngắn cho vòng đời phân tích đồng bộ.

## Technical Context

| Hạng mục | Baseline và thay đổi dự kiến |
| --- | --- |
| Kiến trúc | Modular monolith. React, TypeScript, Vite. Python 3.12 và uv, FastAPI single-worker, SQLAlchemy, PostgreSQL 17.9, Alembic. |
| Dependency | Pillow là đề xuất dependency Backend duy nhất cho phần decode. Kiểm wheel Python 3.12 và lockfile khi triển khai. |
| Storage | PostgreSQL lưu metadata và kết quả. Namespace riêng cho ảnh trong storage root cục bộ cấu hình riêng, bảo toàn cơ chế PDF hiện hành. |
| Kiểm thử | pytest/PostgreSQL, Vitest, Playwright/Chromium, GitHub Actions Full-stack CI, Linux kiểm filesystem thật. |
| Giới hạn | 10 MiB upload, tối đa 8.192 px mỗi chiều và 16.777.216 pixel. Tối đa hai lượt staging/giải mã đồng thời mỗi worker, cấp slot sau kiểm quyền và trước đọc body. Giữ slot qua dọn staging. Kiểm budget RAM và đĩa với hai fixture biên cùng lúc. Số byte biểu diễn đã làm sạch tối đa 80 MiB. |

## Constitution Check

| Nguyên tắc | Trước và sau thiết kế |
| --- | --- |
| I–IV | Chỉ Web + Mock và ba nhãn MT2. KPI nghiên cứu giữ nguyên. ROI minh họa có liên kết nhãn, ảnh và provenance. Cảnh báo Mock và giới hạn khai báo PA giữ vai trò bác sĩ. |
| V, X | Tái dùng D1–D6 và guard 002. Ảnh riêng tư, metadata nhúng bị loại, fixture tổng hợp, log giảm thiểu. Bằng chứng phần mềm được ghi riêng với nghiên cứu và đánh giá lâm sàng. |
| VI–VIII | Deliverables thiết kế để review trước Tasks/Analyze. Một contract chung trước khi triển khai. Đọc phần phụ thuộc trực tiếp 002/003. |
| IX | Một process Backend, đồng bộ, PostgreSQL và storage cục bộ. Dùng lại khóa, audit, pattern publish/reconcile và UI primitives. |

## Project Structure

- Thiết kế tại [research](research.md), [data model](data-model.md), [OpenAPI](contracts/xray-management.openapi.json), [quickstart](quickstart.md).
- Backend dự kiến module xray gồm router, validation, service và provider. Dùng guards từ authorization/cases, phần primitive lưu trữ dùng chung vừa đủ với documents, ORM trong app/db, migration nối ngay sau 0003_medical_record. Tích hợp router qua prefix đã được middleware 002 bảo vệ.
- Frontend dự kiến xray components trong feature namespace, gắn tab qua CaseDetailPage. Giữ DTO và contract Feature 003, Sidebar và Application Layout. Test ở backend/tests, frontend test và frontend/e2e.

## Backend và concurrency

1. Upload/replace kiểm quyền và slot/ID dự kiến trước đọc body. Giới hạn dữ liệu thực đọc, stage và validate ngoài giao dịch dài. Publish tệp mới theo UUID dưới authorized_case_mutation. Giữ thứ tự khóa user/session của 002 rồi SELECT FOR UPDATE ca, kiểm lại membership, ID, slot và latch. Commit metadata và audit ghi thành công. Sau commit đã xác định, thu dọn ảnh cũ. Cleanup lỗi sau commit giữ phản hồi thành công, ghi cảnh báo an toàn và hoãn dọn file không còn tham chiếu. Lỗi trước commit giữ ảnh cũ. Trong giao dịch, sau kiểm quyền, xét ID hiện hành trước (404), rồi latch (409 REPLACE_NOT_ALLOWED), rồi trùng source hash (409 XRAY_DUPLICATE).
2. Đọc metadata, byte và kết quả kiểm quyền, liên kết và ID hiện hành. Dùng snapshot quyền/tài nguyên cùng truy vấn theo 003. Với đọc byte, mở và đọc file trong short read transaction dùng khóa chia sẻ của ca xung đột với khóa cập nhật để file hiện hành không bị dọn trong lúc mở/đọc. Byte đã gửi theo giới hạn D4 hiện hành. Giới hạn quyền ADMIN như 003.
3. Analyze/retry dùng cùng khóa và kiểm ID. Giao dịch ngắn commit trạng thái in_progress và attempt ID trước provider. Yêu cầu sai quyền, body hoặc ID vắng mặt không tạo latch. Không gọi provider khi start commit chưa được xác nhận. Sau xử lý, giao dịch thứ hai kiểm lại quyền, ảnh và attempt hiện hành, rồi ghi trạng thái cuối nguyên tử. Đồng thời trả trạng thái in_progress hoặc kết quả dùng lại. Provider lỗi, audit và quy tắc phục hồi theo [data model](data-model.md).
4. Nếu auth bị thu hồi khi xử lý, bỏ kết quả. Hủy attempt qua đường phục hồi hệ thống, chỉ ghi failed an toàn có điều kiện, không dùng quyền đã thu hồi để ghi dự đoán. Serializing replace/analyze nhờ latch còn tồn tại. Không giữ khóa ca trong lúc gọi provider.
5. Publish là filesystem atomic, DB commit có xác định riêng. Khi DB commit mơ hồ, mở giao dịch mới khóa lại ca và xác minh UUID nào còn được tham chiếu trước khi dọn. Giữ cả hai khi DB chưa xác minh được. Tác vụ startup/maintenance độc quyền quét namespace riêng không tiếp nhận request, chỉ xóa entry hợp lệ đã xác minh không được tham chiếu. Hoãn cleanup nếu DB hoặc root lỗi.

## Frontend

Dùng AuthContext.authorizedRequest, PageHeader, Tabs, Dialog, EmptyState, ErrorState, LoadingState và token hiện hành. X-ray Upload/Replace xác nhận PA và replace rõ ràng, server quyết định cuối cùng. Metadata và toolbar ở viewer trái, prediction panel phải, xếp dọc ở màn hình nhỏ. Fetch byte bằng authenticated request, tạo object URL từ Blob, revoke khi đổi ca/ảnh, lỗi quyền, logout, unmount hoặc phản hồi bị bỏ. Access token chỉ dùng ở header. Tải ảnh nền giữ semantics idle của 003.

Mỗi request gắn generation của lượt vào ca, imageId và operation epoch. Abort khi có thể và kiểm generation trước khi ghi state để chặn A→B→A và callback của thao tác cũ. Khi thay ảnh, reset transform/ROI/prediction và bỏ byte của ID cũ. Khi lỗi stale ID, tải lại metadata hiện hành trước khi cho thao tác tiếp.

Tính fit từ kích thước ảnh chuẩn và viewport. Ánh xạ mỗi ROI từ tọa độ chuẩn hóa sang vùng ảnh đã fit (tính cả lề), dùng chung phép biến đổi zoom/pan cho DOM ảnh và overlay. Kẹp pan theo viewport khi vượt vùng xem. Resize tính lại fit, reset về zoom 1 và pan 0. Ảnh đã chuẩn hóa ở backend nên viewer không áp orientation lần hai. Kiểm ROI chạm biên, ảnh đứng/ngang/xoay/mirror và điều khiển bàn phím.

## Verification và bàn giao

| Coverage | Thiết kế và phép kiểm |
| --- | --- |
| FR-001, NFR-001, SC-002 | Contract/Backend, ma trận 002/D1–D6, cross-case, stale ID, thu hồi, read integrity, no-store và nosniff. |
| FR-002–004, NFR-002, SC-001 | Validation/metadata, body streaming, các ngưỡng, sniff, decode, EXIF và định dạng nhiều frame. |
| FR-005–007, SC-001–002 | Private storage, audit và failure injection cho rollback, commit mơ hồ, orphan, double upload, double replace và hai thứ tự replace/analyze. |
| FR-008–010, NFR-004, SC-003 | Mock, ràng buộc DB, lifecycle, retry, hash, kết quả hợp lệ/lỗi và restart. |
| FR-011–012, NFR-003, SC-004 | Unit transform, Vitest lifecycle, E2E màn hình nhỏ/desktop, focus, reset, A→B→A và stale ảnh/kết quả. |

Codex sở hữu migration, contract, guards, storage/transaction và CI. Antigravity sở hữu phần provider tổng hợp và kiểm thử provider phù hợp, tích hợp UI và E2E. Nhóm provider có thể triển khai song song Backend Core sau khi giao diện provider được duyệt. Backend Completion Gate yêu cầu migration/constraints, contract và smoke thực trên PostgreSQL, quyền, fault/concurrency, fixtures và audit có bằng chứng pass trước khi bắt đầu Frontend. Bàn giao contract version, fixture provenance, môi trường chạy và kết quả targeted. Reviewer độc lập kiểm quyền, storage/rollback, state race, ROI và bằng chứng trước acceptance.

Dùng workflow hiện có. Backend kiểm cả đường dẫn symlink/reparse theo nền tảng và symlink thật trên Linux. E2E cấp root riêng dưới RUNNER_TEMP, quyền 700, kiểm hard link và same filesystem trước khởi động, cleanup sau khi dừng backend kể cả khi test lỗi. Giữ test 002/003 và lượt readiness stack dừng. Targeted trong implementation, sửa và rerun lỗi cùng regression liên quan. Full stack/lint/typecheck/build và Required CI trên cùng revision tại acceptance.
