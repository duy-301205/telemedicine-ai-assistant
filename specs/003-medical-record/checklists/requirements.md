# Specification Quality Checklist: 003 — Medical Record Management (Web + Mock AI)

**Mục đích** — Rà chất lượng đặc tả trước khi chuyển sang lập kế hoạch.

**Ngày** — 2026-12-03

**Feature** — [spec.md](../spec.md)

## Content Quality

- [x] Yêu cầu mô tả hành vi và dữ liệu quan sát được, để lựa chọn framework, lưu trữ và contract chi tiết cho Plan.
- [x] Tập trung vào tiếp nhận hồ sơ và đối chiếu nguồn phục vụ bác sĩ.
- [x] Luồng và tiêu chí đọc được với người duyệt nghiệp vụ.
- [x] Đủ các phần bắt buộc của template.

## Requirement Completeness

- [x] Không còn marker yêu cầu Clarify.
- [x] FR có điều kiện và kết quả kiểm thử được.
- [x] SC có số lượng, tỷ lệ hoặc điều kiện đạt cụ thể.
- [x] Có thể kiểm tra SC độc lập với công nghệ triển khai.
- [x] Có kịch bản nghiệm thu cho cả ba user story.
- [x] Có ca biên của PDF, dữ liệu mock, quyền đọc và thử lại.
- [x] Phạm vi và các hạng mục loại trừ được ghi rõ.
- [x] Ghi baseline Foundation, giả định demo và giới hạn MVP.

## Feature Readiness

- [x] SC-001–SC-007 bao phủ FR-001–FR-011.
- [x] Các kịch bản bao phủ tạo ca, lưu và xem PDF, hiển thị mock và đối chiếu nguồn.
- [x] Kết quả mong đợi trong các kịch bản nhất quán với SC.
- [x] Kiến trúc chi tiết, API contract và phương án triển khai được dành cho Plan.

## Notes

Checklist đánh giá tài liệu. SC vẫn cần bằng chứng từ kiểm thử sau triển khai. Mặc định MVP được ghi trong phần Assumptions để người dùng rà soát khi duyệt.

Rà lại FR-004, SC-003 và các kịch bản liên quan sau khi chốt quyền ở Feature 002 và Feature 003. Checklist Specify trước đây chưa bao gồm ma trận quyền mới.
