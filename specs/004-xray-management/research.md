# Research — 004 X-ray Management

## R1 — Decode, giới hạn và dữ liệu nhúng

**Quyết định** — Dùng Pillow cho PNG/JPEG tĩnh. Repo có pypdf cho PDF nhưng không có decoder ảnh được khai báo. Chốt phiên bản tương thích Python 3.12, kiểm wheel và cập nhật uv lock trong implementation.

**Lý do** — Kiểm Origin, CSRF và quyền trước body. Chỉ nhận body raw không nén ở HTTP, kiểm Content-Length nếu có và đếm byte khi stream, dừng ở ngưỡng 10 MiB. Allowlist theo parser, kiểm header dimensions trước verify và full decode, reopen sau verify, tắt truncated-image tolerance, từ chối bomb warning/error, ảnh đa khung và PNG có acTL kể cả APNG một frame. Giới hạn metadata giải nén ở decoder, đề xuất 1 MiB/chunk và 4 MiB tổng metadata PNG. Giới hạn hai lượt staging/giải mã đồng thời trên worker, mỗi lượt có trần riêng cho input và output. Giữ backpressure trước khi đọc body và dọn staging khi kết thúc hoặc lỗi. PA là khai báo, không suy ra bằng parser. [Pillow Image](https://pillow.readthedocs.io/en/stable/reference/Image.html) · [PNG/APNG](https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#png)

**Phương án xem xét** — Dùng MIME client hoặc kiểm magic bytes thiếu bằng chứng decode. Thư viện xử lý ảnh nặng hơn tăng dependency mà không cần cho prototype.

## R2 — Biểu diễn và orientation

**Quyết định** — Hash SHA-256 của byte nguồn khi stream để khớp fixture. Decode rồi áp EXIF orientation hợp lệ 1–8 đúng một lần, ghi width/height sau transform. EXIF vắng mặt dùng 1. Orientation sai kiểu/ngoài miền bị từ chối. Encode lossless PNG chuẩn từ pixel đã định hướng, dựng container sạch và không sao chép EXIF, XMP, ICC, PNG text, thời gian nhúng hay filename. Không giữ byte nguồn sau staging. Giới hạn PNG đầu ra 80 MiB và lưu digest cùng kích thước của PNG riêng với source hash. Preserve grayscale 8/16-bit và RGB/RGBA 8-bit trong nhóm mode hỗ trợ, test alpha/palette, PNG 16-bit grayscale và hướng có mirror. Các mode ngoài allowlist được từ chối rõ. Provider đọc cùng PNG đã kiểm toàn vẹn, dùng hash byte nguồn cho catalog. [Pillow EXIF transpose](https://pillow.readthedocs.io/en/stable/reference/ImageOps.html#PIL.ImageOps.exif_transpose)

**Lý do** — Overlay và provider dùng cùng hệ trục hiển thị. PNG lossless tránh thêm tổn hao JPEG. JPEG nguồn đã nén và metadata nguồn không còn sau nhập, nên Feature 008 cần đánh giá riêng tiền xử lý khi tích hợp. Thông tin MIME nguồn được giữ nội bộ. Metadata API dùng MIME và kích thước byte của rendition đọc được.

**Phương án xem xét** — Trả byte nguồn giữ metadata nhạy cảm. Giữ thêm bản gốc riêng làm tăng dữ liệu lưu và nghĩa vụ bảo vệ. Chỉ xoay ở browser khiến provider và viewer dễ lệch.

## R3 — Khóa ca và bền vững file

**Quyết định** — Dùng UUID mới mỗi lần replace, vị trí file riêng và primitive publish không overwrite. Tái dùng kiểm root, stage độc quyền, kiểm link/reparse, hard-link publication và fsync từ PDF qua phần dùng chung nhỏ. Private root X-ray tách khỏi root PDF, ACL chỉ Backend/operator, không phục vụ tĩnh. Dùng authorized_case_mutation, khóa user/session rồi khóa ca. Ghi kết quả analyze theo attempt ID, tách start và finish. Xem [plan](plan.md) và [data model](data-model.md).

**Lý do** — Phân xử compound state dưới khóa D1–D6 thay vì chỉ khóa hàng ảnh có thể chưa tồn tại. Tệp cũ còn khả dụng nếu DB rollback. Commit mơ hồ cần reconcile bằng transaction mới. Dọn mồ côi lúc startup hoặc maintenance độc quyền, không phỏng đoán khi chưa đọc được DB.

**Phương án xem xét** — Overwrite cùng path làm rollback không bảo toàn ảnh. Queue/worker tạo thêm hạ tầng. Giữ khóa qua cả provider tăng thời gian chặn thu hồi quyền và không tự tạo latch bền vững nếu transaction rollback.

## R4 — Provider, provenance và kiểm thử

**Quyết định** — Provider nhận imageId, source digest, PNG bytes đã kiểm toàn vẹn và dimensions chuẩn, trả danh tính/version và succeeded/no_fixture hoặc lỗi phân loại. Boundary kiểm nhãn, miền, finite score, box và dims trước persistence. Catalog chỉ dùng byte nguồn exact-match. Fixture sinh từ hình tổng hợp có script/seed hoặc mô tả tái lập, digest và nhãn Mock cố định. Dùng mẫu orientation, mẫu ngoài catalog, fixture hỏng riêng cho test. Kết quả ảnh ngoài fixture không có dự đoán.

**Phương án xem xét** — Match filename dễ sai lệch và lộ dữ liệu. Điểm mặc định cho ảnh ngoài catalog dễ bị hiểu nhầm. Reuse giao diện trạng thái và error convention 003, giữ hình học và output riêng cho X-ray.
