# Research — Feature 003

## R1 — PDF Viewer

**Quyết định** — Dùng pdfjs-dist trực tiếp với React canvas và lớp đánh dấu HTML. Metadata ứng viên 6.5.438 công bố Apache-2.0 và Node `>=22.13.0 || >=24`, phù hợp Node 22.17.1 đang pin. Bundle worker cùng phiên bản qua Vite, phục vụ cùng origin. PDF.js nhận byte qua `getDocument({ data })` sau khi client đã xác thực lấy đủ file. [Metadata npm](https://registry.npmjs.org/pdfjs-dist/6.5.438) · [PDF.js API](https://mozilla.github.io/pdf.js/api/draft/module-pdfjsLib.html) · [Vite URL imports](https://vite.dev/guide/assets.html#explicit-url-imports)

**Lý do** — Canvas cho phép đặt vùng nguồn chính xác và nhận byte tải từ endpoint đã xác thực. Dùng thư viện để render trang, không đưa trình xem tiêu chuẩn có action/script, form hay attachment vào UI. Dùng worker cục bộ và tài nguyên font/CMap/WASM cục bộ nếu corpus PDF yêu cầu. Kích thước CSS quyết định vị trí đánh dấu; DPR chỉ đổi kích thước bitmap.

**Phương án đã xét** — Viewer mặc định qua iframe thiếu giao diện điều khiển vùng nguồn. React-PDF (MIT) cho sẵn component nhưng vẫn cần overlay và thêm một lớp phụ thuộc. [React-PDF](https://github.com/wojtekmaj/react-pdf#license)

**Xác minh khi triển khai** — Khoá patch đã duyệt sau khi rà advisory và license. Chạy npm ci/build với Node 22.17.1 và Chromium. Xác nhận worker cùng phiên bản và tài nguyên được phục vụ cục bộ. Smoke PDF text, PDF ảnh, PDF CropBox/rotation và các kích thước viewport.

## R2 — Kiểm tra và tải PDF

**Quyết định** — pypdf 7.2.0 (BSD-3-Clause, Python >=3.10) đã pin bằng uv cho Python 3.12 sau khi rà metadata và advisory của upstream. [PyPI](https://pypi.org/project/pypdf/7.2.0/) · [Advisory](https://github.com/py-pdf/pypdf/security/advisories). Dùng luồng byte thô application/pdf để kiểm giới hạn ngay khi đọc request. Tên file qua header mã hóa UTF-8 percent; không tham gia định vị file. [PdfReader](https://pypdf.readthedocs.io/en/stable/modules/PdfReader.html) · [Giấy phép](https://github.com/py-pdf/pypdf/blob/main/LICENSE)

**Lý do** — Không cần multipart parser cho một file. Kiểm header PDF và parser strict, từ chối mọi tài liệu mã hoá, buộc đọc cây trang và đối tượng/nội dung trang cần thiết để phát hiện cấu trúc hỏng thay vì chỉ đọc đuôi file hoặc page count. Kiểm tra view box hữu hạn, kích thước dương và rotation hợp lệ. Biên 10 MiB tính theo byte thực nhận, kể cả không có Content-Length. pypdf không thay một trình render đầy đủ. Lỗi render còn lại được xử lý ở viewer, và bộ mẫu PDF hỏng/không đọc được là cổng xác minh của parser.

**Phương án đã xét** — Multipart dễ mở rộng nhiều field nhưng cần parser và hai giới hạn. Lưu blob trong PostgreSQL đơn giản hóa giao dịch nhưng không theo cách tách storage được yêu cầu.

## R3 — Nhất quán và quyền truy cập

**Quyết định** — Dùng root riêng, staging cùng filesystem, tên file do server sinh, publish nguyên tử không ghi đè, rồi mới commit metadata. Khoá hàng ca để phân xử ghi đồng thời, kèm UNIQUE ở DB. [PostgreSQL row locks](https://www.postgresql.org/docs/17/explicit-locking.html#LOCKING-ROWS)

**Lý do** — Một instance demo đủ dùng. Storage đặt ngoài webroot và chỉ backend có quyền ghi. Các route dùng access token của Feature 002, với RBAC và kiểm quyền từng ca ở backend. UUID dùng để định danh và kiểm quan hệ. Web lấy phiên từ luồng Authentication, dùng HTTPS nội bộ cùng origin ngoài loopback. Giữ readiness riêng.

**Phương án đã xét** — Dựa vào mạng nội bộ hoặc UUID không đủ để test từ chối truy cập. Token demo dùng chung đã bị loại khỏi thiết kế vì không gắn được người dùng và quyền từng ca. Object storage thêm hạ tầng và không cần cho một instance.

## R4 — Mock Provider và tọa độ

**Quyết định** — Fixture ghép theo SHA-256 của toàn bộ byte PDF và xác minh trùng byte với fixture đã đăng ký trước khi trả dữ liệu. Trích xuất cục bộ, đồng bộ theo request. Chuẩn hóa vùng nguồn theo viewport đã áp dụng intrinsic rotation của PDF. [Phép đổi viewport của PDF.js](https://mozilla.github.io/pdf.js/examples/)

**Lý do** — PDF trùng tên, sửa byte hoặc tài liệu lạ không nhận trích dẫn. Không có job đang chạy dở trong DB. Một interface tài liệu → kết quả có nguồn và trạng thái cho phép gắn adapter thực về sau. Dùng tỉ lệ vùng trên kích thước trang CSS nên đổi kích thước vẫn giữ vị trí.

**Phương án đã xét** — Fallback theo tên, trích đoạn suy diễn và trích dẫn mặc định không bảo đảm nguồn. Job queue và polling thêm trạng thái vận hành cho thao tác mock cục bộ.

## R5 — Phân quyền theo ca

**Quyết định đã duyệt** — Kết hợp guard Authentication 002 với một bác sĩ phụ trách và một loại membership cho mỗi ca. Dùng khóa hàng ca để phân xử ghi đồng thời với thu hồi quyền. Với yêu cầu có ID tài nguyên, trả cùng 404 cho trường hợp ngoài quyền và không tồn tại. Chi tiết D1–D6 ở [Plan](plan.md#resource-authorization-d1d6).

**Lý do** — Mô hình có nguồn quyền rõ ràng cho ca do STAFF tạo, cho phép thu hồi mà không cấp quyền lâm sàng cho ADMIN. Cùng chính sách áp dụng qua danh sách, metadata, nội dung PDF và kết quả.

**Phương án đã xét** — Chỉ cấp quyền cho người tạo khiến ca do STAFF tạo thiếu bác sĩ phụ trách hoặc cần thêm bước chuyển giao. Quyền theo nhóm/phòng ban hoặc ACL theo từng field vượt nhu cầu prototype.

Danh sách User Management 002 dành cho ADMIN và trả trường dư cho bộ chọn. Hai danh sách theo thao tác dùng chung truy vấn User, kiểm quyền riêng và chỉ trả UUID, display name và role.
