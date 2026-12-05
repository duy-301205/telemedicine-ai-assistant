# Specification Quality Checklist: 003 — Medical Record Management (Web + Mock AI)

**Mục đích** — Rà chất lượng đặc tả trước khi chuyển sang lập kế hoạch.

**Rà soát** — 2026-12-05

**Feature** — [spec.md](../spec.md)

## Content Quality

- [x] Yêu cầu hành vi có thể quan sát được. Ràng buộc PostgreSQL và storage riêng tư được giữ theo phạm vi giao. Framework và thiết kế chi tiết nằm trong Plan.
- [x] Tập trung vào tiếp nhận hồ sơ và đối chiếu nguồn phục vụ bác sĩ.
- [x] Luồng và tiêu chí đọc được với người duyệt nghiệp vụ.
- [x] Đủ các phần bắt buộc của template.

## Requirement Completeness

- [x] Không còn marker yêu cầu Clarify.
- [x] FR có điều kiện và kết quả kiểm thử được theo chính sách được duyệt. FR-004 và SC-003 xác định hành vi bắt buộc khi có và khi thiếu quyền.
- [x] SC có số lượng, tỷ lệ hoặc điều kiện đạt cụ thể.
- [x] Có thể kiểm tra SC độc lập với công nghệ triển khai.
- [x] Có kịch bản nghiệm thu cho cả ba user story.
- [x] Có ca biên của PDF, tải đồng thời, lưu lỗi, gọi trực tiếp trái quyền, thu hồi quyền, kết quả mock và trích dẫn sai hoặc không render được.
- [x] Phạm vi và các hạng mục loại trừ được ghi rõ.
- [x] Ghi baseline Foundation, giả định demo và giới hạn MVP.

## Feature Readiness

- [x] SC-001–SC-007 bao phủ FR-001–FR-011.
- [x] Các kịch bản bao phủ tạo ca, lưu và xem PDF, hiển thị mock và đối chiếu nguồn.
- [x] Kết quả mong đợi trong các kịch bản nhất quán với SC.
- [x] Kiến trúc chi tiết, API contract và phương án triển khai được dành cho Plan.

## Notes

Checklist đánh giá tài liệu. SC vẫn cần bằng chứng từ kiểm thử sau triển khai. Mặc định MVP được ghi trong phần Assumptions để người dùng rà soát khi duyệt.

PR #16 đã merge. Cây Git của merge commit trùng với checkout CI cuối. Ngoại lệ SC-007 của Feature 002 và bàn giao cleanup timer được ghi tại [T049](../../002-authentication-user-management/tasks.md#đối-chiếu-nghiệm-thu-t047--2026-12-05).

Người dùng đã duyệt [ma trận vai trò và quyền theo ca](../plan.md#resource-authorization-d1d6). Data model và OpenAPI đã mô tả phương án assignment và membership cùng bộ chọn tài khoản, kèm traceability kiểm thử trong Quickstart.
