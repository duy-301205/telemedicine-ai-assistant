# Agent working agreement

## Nguồn sự thật
- `PROJECT.md`: đề tài, phạm vi, KPI, stack đã giao và lộ trình.
- `.specify/memory/constitution.md`: nguyên tắc bắt buộc sau khi được duyệt.
- `specs/<feature>/spec.md`, `plan.md`, `tasks.md` và contract liên quan: đặc tả triển khai feature đã duyệt. Nếu mâu thuẫn với PROJECT hoặc constitution, dừng phần bị ảnh hưởng và báo cáo; không tự sửa yêu cầu.

## Phân công
- Codex: chủ trì Spec Kit, Backend, AI, database, API, migration và backend test.
- Antigravity: Frontend, UI/UX, tích hợp API, frontend/browser test; không tự đổi contract hoặc backend.
- Người dùng duyệt phạm vi, spec/plan, quyết định ảnh hưởng dữ liệu/hạ tầng và merge/release. Chuyên gia duyệt quy tắc y tế, nhãn hồ sơ và nhận định. Reviewer kiểm tra độc lập.

## Tiết kiệm context
Đọc file này, nguyên tắc và phần PROJECT liên quan; chỉ đọc spec/plan/task/contract của feature được giao, mở rộng sang feature khác nếu có dependency trực tiếp. Tìm file bằng search trước, đọc đoạn liên quan, không quét toàn bộ repo hoặc lịch sử chat khi không cần. Không sinh tài liệu trùng lặp. Chỉ một feature/spec đang lập kế hoạch tại một thời điểm, trừ khi người dùng duyệt khác.

## Quy trình
1. PLAN: kiểm tra git status, source, dependency và hiện trạng; dùng Specify → Clarify khi cần → Plan → Tasks → Analyze trước khi triển khai. Chỉ lập kế hoạch feature hiện tại, không tự code.
2. IMPLEMENT: chỉ thực hiện task ID được giao và đã Ready; nêu phạm vi, file và kiểm thử. Giữ code hiện có nếu đáp ứng đặc tả. Không tự thêm dependency hoặc mở rộng scope. Không tự chạy toàn bộ backlog. Khi task không thể làm, báo BLOCKED.
3. VERIFY: chạy test/lint/typecheck/build liên quan theo lệnh thực tế trong repo; review API, lỗi, quyền, edge case và regression; không giả số liệu hay tắt test để PASS. Lệnh chưa có phải ghi rõ.
4. HANDOFF: cập nhật trạng thái task (đánh dấu hoàn thành chỉ khi đủ bằng chứng), ghi ngắn file/commit, lệnh và kết quả, blocker, dependency tiếp theo. Không chỉnh sửa task của Agent khác đồng thời; phối hợp merge Git và chốt API trước khi code song song.

## Definition of Done
Acceptance criteria đạt với bằng chứng; test liên quan pass; API/spec và code đồng bộ; không có blocker; review/CI theo mức áp dụng. Phân biệt mock, AI thật, đánh giá nghiên cứu và kiểm định lâm sàng. Không tự merge/deploy hoặc thao tác phá hủy, không commit secret, dữ liệu y tế, model/dataset hạn chế quyền; không gửi dữ liệu nhạy cảm cho dịch vụ ngoài khi chưa được phép.

Trả lời và báo cáo bằng tiếng Việt; giữ thuật ngữ kỹ thuật khi cần. Ưu tiên phương án nhỏ, khả thi; AI chỉ hỗ trợ bác sĩ. Không thay đổi KPI hoặc thêm chức năng ngoài PROJECT.md.
