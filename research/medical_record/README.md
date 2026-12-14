# MT1 · Hồ sơ tổng hợp

Research CLI dùng pipeline MT1 chung. Chỉ đăng ký dữ liệu hư cấu đã được người dùng duyệt gửi Cloud. Không đưa dữ liệu, kết quả hoặc khóa vào Git. Xem [lệnh chạy PowerShell](../../specs/007-real-medical-record-ai/quickstart.md#g1--milestone-a).

## Chuẩn bị mẫu

Trong datasets/development/ đặt 5–10 PDF chữ tiếng Việt ở pdfs/ và nhãn cùng tên gốc ở ground_truth/ (.json). Mỗi hồ sơ một hoặc hai trang, tối đa 10 MiB. Nên có phủ định, nhiều thuốc và bảng kẻ ô, thiếu nhóm, văn bản lặp, dị ứng, nhiều xét nghiệm và mâu thuẫn. Thử riêng scan và lỗi. Nhãn theo [protocol](../../specs/007-real-medical-record-ai/research.md) gồm nhóm, giá trị, assertion, ngữ cảnh, trang, nguyên văn, thiếu và vùng chuẩn nếu có. Dành riêng validation/ và test/ cùng cấu trúc. Không chuyển mẫu phát triển hoặc biến thể vào test độc lập. Lưu đầu ra cục bộ trong experiments/.

## Đăng ký thủ công hồ sơ tổng hợp

1. Người dùng kiểm nguồn gốc tổng hợp, đọc cả lớp text và hình, loại định danh và xác nhận cho phép gửi nội dung mẫu tới Cloud. Nếu không chắc, không đăng ký. Hash chỉ kiểm tính toàn vẹn.
2. Tại thư mục này dùng PowerShell `(Get-FileHash -Algorithm SHA256 -LiteralPath ./datasets/development/pdfs/full.pdf).Hash.ToLowerInvariant()` trên đúng bản đã duyệt.
3. Tạo hoặc bổ sung phần tử vào manifest.local.json cục bộ theo dạng dưới đây. Thay chuỗi minh họa bằng digest thật của mẫu đã duyệt. Không đăng ký tự động từ upload.

~~~json
{"version":1,"documents":[{"sha256":"<64 ký tự hex thường>","synthetic_confirmed":true,"cloud_approved":true}]}
~~~

4. Cấu hình MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST bằng đường dẫn tuyệt đối phía server và CLI, chỉ người quản lý được ghi. Pipeline kiểm lại trước mỗi request, kể cả retry. Thiếu file, sai schema, trùng digest, thiếu xác nhận hay hash lạ đều chặn gửi. Xóa mục để thu hồi, duyệt lại khi PDF thay đổi. Tạo manifest chỉ ghi nhận phê duyệt. Chạy CLI mới bắt đầu xử lý.
