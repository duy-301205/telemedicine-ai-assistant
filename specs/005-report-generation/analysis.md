# Specification Analysis Report — Feature 005

**Ngày** 2026-12-06 · **Baseline** 96d31106d0eab306221b8842e625fcdb555938f0 / c31ddc2969c05b9c1b29509bd26e53449bbaa188.

## Baseline giao diện

- f03958d chỉ thay đổi CSS chạy thật. ApplicationLayout chịu ảnh hưởng ở sidebar/topbar sticky, màn hình nhỏ và overlay. Login/StateViews dùng state box mở rộng. XrayWorkspace/XrayUploadDialog nhận gap của stack. Medical Record và X-ray cần kiểm điều hướng, trạng thái và viewer liên quan.
- CI 47635051885 chạy trên tree 6d4541eb0d6df03c75aadee5b21282e780de9322. CSS hiện tại được xác minh riêng trên baseline nêu trên.
- Targeted Vitest gồm authentication/routes, readiness, dashboard, medical-record/cases, upload, citation, xray/workspace và viewer. Lượt mặc định có 41 PASS, 5 FAIL do timeout hoặc dữ liệu còn tải. Chạy lại cùng 8 file với `npm run test -- --maxWorkers=1` và các đường dẫn đó đạt **46/46 PASS**, không đổi assertions.
- Chromium với CSS thực và fixture markup đại diện đạt ở **1280 px và 390 px**: scroll, sticky/fixed, chiều rộng state box, stack gap, thứ tự menu và modal. Kiểm tra này đo CSS layout, còn tương tác React được bao phủ bằng Vitest targeted. Chưa chạy real-stack browser E2E trong lượt baseline. Không phát hiện lỗi CSS tái hiện được và không đổi production.

## Findings và xử lý

| ID | Loại | Mức ban đầu | Nguồn | Xử lý |
| --- | --- | --- | --- | --- |
| I01 | Nhất quán | MEDIUM | Plan Agent allocation, Tasks Dependencies | Đồng bộ plan với batch tuần tự cùng working tree. Codex giữ trách nhiệm Backend/contract, Antigravity đóng góp có giới hạn theo DTO đã chốt. |
| C01 | Bao phủ | HIGH | Data model Audit, T009 | Ghi tên trường audit_logs và ràng buộc hiện hành vào mục canonical. T009 dẫn chiếu các trường triển khai. |
| U01 | Thiếu đặc tả | HIGH | Data model Protocol, POST /reports, Quickstart G2 | Làm rõ mất ACK commit, đọc lại workspace, retry request cũ theo precondition hiện hành. T008/T009 kiểm cả đã commit, chưa commit và precondition đổi. |
| I02 | Nhất quán | MEDIUM | T002, T009, repo migrations | Đổi đường dẫn migration sang backend/migrations/versions/. |

Kiểm tra lại sau xử lý không còn finding mở trong tài liệu. Không thấy vi phạm Constitution, vòng phụ thuộc, task ngoài phạm vi hoặc yêu cầu trùng cần gộp. R01–R07, KPI, 004 closure và Zoom của 006 giữ theo PROJECT/spec.

## Coverage Summary

| Requirement Key | Has Task? | Task IDs |
| --- | --- | --- |
| FR-001 | Có | T004–T005, T010 |
| FR-002 | Có | T003, T006–T007 |
| FR-003 | Có | T003–T007, T017 |
| FR-004 | Có | T006–T007 |
| FR-005 | Có | T002, T005, T008–T010, T015–T016 |
| FR-006 | Có | T003–T004, T008–T010, T013, T015, T017 |
| FR-007 | Có | T010, T015–T017 |
| FR-008 | Có | T001, T011–T013, T015–T016 |
| FR-009 | Có | T008–T010, T013 |
| NFR-001 | Có | T003, T005, T008–T017 |
| NFR-002 | Có | T016–T018 |
| NFR-003 | Có | T002, T008–T014, T016 |
| SC-001 | Có | T003–T007, T010, T014, T017–T018 |
| SC-002 | Có | T003–T004, T008–T010, T013–T015, T018 |
| SC-003 | Có | T002, T008–T010, T014, T018 |
| SC-004 | Có | T001, T011–T014, T018 |
| SC-005 | Có | T015–T018 |
| SC-006 | Có | T018–T024 |

12/12 acceptance scenarios và G1–G6 có task. T004/T008/T013 chuẩn bị contract tests trước khi route tương ứng được viết. T010 triển khai workspace/generate/history/detail, T013 triển khai export, T014 kiểm 5 operation trước khi T015 bắt đầu. T020–T024 tách review, remediation, Required CI, xác nhận của người dùng và closure.

## Constrained-field coverage

| Canonical location | Fields | Implementing tasks |
| --- | --- | --- |
| [report_versions](data-model.md#report_versions) | report_versions.id, report_versions.case_id, report_versions.version, report_versions.created_by, report_versions.created_at | T002 |
| [report_versions](data-model.md#report_versions) | report_versions.generator_id, report_versions.generator_version, report_versions.source_fingerprint | T002, T005, T007, T009 theo trường |
| [report_versions](data-model.md#report_versions) | report_versions.schema_version, report_versions.source_snapshot, report_versions.content | T002, T003, T005, T007 theo trường |
| [report_current](data-model.md#report_current) | report_current.case_id, report_current.report_id | T002, T009 |
| [audit_logs](data-model.md#audit) | audit_logs.actor_user_id, audit_logs.action, audit_logs.outcome, audit_logs.occurred_at, audit_logs.case_id, audit_logs.report_version_id, audit_logs.reason_code | T009 |

## Metrics và bước kế tiếp

- 24 task, 18/18 FR/NFR/SC có task (100%), 12/12 acceptance scenarios, 5/5 operation, 20/20 trường ràng buộc có citation tại task triển khai.
- 0 task không có traceability. Sau sửa còn 0 ambiguity, 0 duplication, 0 critical issue. Đây là kết quả kiểm tài liệu, chưa phải kết quả implementation hoặc Independent Review.
- Batch 1 Ready gồm T001–T003 cho Codex. Sau mỗi task chạy kiểm thử đã chỉ định, rồi bàn giao DTO chốt sang Batch 2 và generator. Chỉ bắt đầu implementation trong phiên được giao riêng.
