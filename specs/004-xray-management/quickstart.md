# Quickstart — Nghiệm thu 004 sau triển khai

Dùng tài khoản thử và fixture tổng hợp. Theo [setup 003](../003-medical-record/quickstart.md), chạy Docker Compose với DB thử bằng docker compose up -d --wait db. Chuẩn bị DATABASE_URL, TEST_DATABASE_URL, MEDICAL_RECORD_STORAGE_ROOT và X_RAY_STORAGE_ROOT riêng, quyền ghi riêng Backend và hard link cùng filesystem. X-Ray root không nằm dưới webroot hoặc root PDF. Cấu hình test secrets qua môi trường của runner.

- Trong backend chạy uv sync --locked, uv run --locked alembic upgrade head, uv run --locked alembic current và uv run --locked telemedicine-backend. Xác nhận head 0004_xray_management và readiness 200. Trên DB thử thứ hai kiểm upgrade, downgrade trống về 0003, upgrade lại, rồi kiểm downgrade từ chối khi có dữ liệu X-ray.
- Trong frontend chạy npm ci, npm run dev -- --host 127.0.0.1 --port 5173 --strictPort. Mở 127.0.0.1:5173, đăng nhập bằng DOCTOR và thử lại nghiệp vụ với STAFF đã cấp membership.
- Backend chạy uv run --locked ruff check ., uv run --locked ruff format --check . và uv run --locked pytest -k xray khi kiểm targeted. Frontend chạy npm run test -- xray, npm run lint, npm run format:check, npm run typecheck, npm run build. E2E chạy npx playwright install chromium và npm run test:e2e -- --grep xray --trace off với stack đang chạy. Dùng nhãn/test name xray cho các lệnh lọc sau khi test được tạo.

| Kịch bản | Thực hiện | Kết quả quan sát |
| --- | --- | --- |
| SC-001 | Mở ca trống, upload PNG/JPEG, xác nhận PA, thay trước khi chạy, đọc ID cũ. Thử 2 upload, 2 replace, rồi barrier replace/analyze ở cả hai thứ tự. | Đúng một ảnh hiện hành, ảnh cũ 404, rollback giữ ảnh cũ. Start thắng thì replace bị chặn. Replace thắng thì analyze ID cũ bị chặn. |
| SC-001 | Gửi byte giả định dạng, tệp truncated, APNG, vượt byte/cạnh/pixel, thiếu PA và payload không khai Content-Length. | Từ chối đúng code, không xuất hiện ảnh lỗi. Ảnh định hướng hợp lệ trả PNG sạch không còn metadata nhạy cảm. |
| SC-002 | Thử phiên hết/thu hồi, ADMIN, người ngoài ca, nhầm case ID, thu hồi trước commit. Kiểm header, digest mismatch, symlink, publish lỗi, DB lỗi trước và sau commit giả lập, và orphan startup. | Không rò dữ liệu, 404 nhất quán theo contract, no-store, nosniff cho byte. Chỉ file không được tham chiếu bị dọn. Audit vừa đủ và không có trường cấm. |
| SC-003 | Chạy ảnh khớp và không khớp, chia hai request đồng thời, fault runtime, fixture hỏng, restart sau start trước finish. Retry trên cùng image ID. | Có đúng ba điểm khi thành công, no_fixture vẫn xem được, không có điểm/ROI cho lỗi. Retry tôn trọng phân loại. Mọi lượt đã start khóa replace. |
| SC-004 | Chọn nhãn/ROI ở desktop và 390 px với ảnh đứng/ngang/xoay; fit, phóng, kéo, đổi kích thước, reset. Chuyển A→B→A khi upload/replace/analyze chờ và mô phỏng callback cũ. | ROI đúng vùng, có điều khiển bàn phím và nhãn Mock. Không còn ảnh, prediction, overlay hoặc URL cũ sau thay ảnh hoặc mất quyền. |

Đối chiếu runtime OpenAPI với [contract](contracts/xray-management.openapi.json). Lưu revision/tree, dữ liệu fixture, lệnh và kết quả thực. Khi fail, sửa rồi chạy lại các ca ảnh hưởng. Tại acceptance chạy full regression 002/003/004 và Required CI theo [plan](plan.md). Người dùng nghiệm thu trên revision đủ bằng chứng. Kết quả này thuộc Web + Mock.


## T023 — User Acceptance

- [ ] Đối chiếu PR head, checkout SHA/tree và run T022 trong tasks.md. Xác nhận Backend, Frontend và Playwright đều đạt, gồm readiness backend-on/off. Dùng dữ liệu tổng hợp.
- [ ] SC-001, FR-002–006, NFR-002. Đối chiếu upload PNG/JPEG, khai báo PA, replace, giới hạn đầu vào, metadata/orientation và bằng chứng cạnh tranh/rollback trong bảng.
- [ ] SC-002, FR-001/005–007, NFR-001. Đối chiếu DOCTOR/STAFF, ADMIN/ngoài ca, thu hồi quyền, ID cũ, private bytes và audit. Dùng bằng chứng Backend cho lỗi filesystem và lỗi giao dịch.
- [ ] SC-003, FR-008–011, NFR-004. Đối chiếu ba điểm Mock, no_fixture, retry, latch và recovery. Xem provenance fixture và trạng thái lỗi trong CI.
- [ ] SC-004, FR-011–012, NFR-003. Đối chiếu viewer desktop/390 px, zoom/pan/reset, ROI, thao tác bàn phím, cảnh báo và cách ly trạng thái khi đổi ca/ảnh.
- [ ] Ghi xác nhận của người dùng, revision nghiệm thu và sai lệch quan sát được trong tasks.md. Phạm vi nghiệm thu là Web + Mock, KPI MT2 chưa được đo.
