# 007 · Từ tài liệu tới kết quả

## D1 · Trong bộ nhớ
- Document.pages gồm ít nhất một trang đánh số từ 1 theo PDF, giữ MediaBox, CropBox và rotation. Page.blocks theo thứ tự đọc, Block.id duy nhất dạng P1-B001, Block.text nguyên văn cùng loại và tham chiếu tiêu đề có thật. Block.spans ánh xạ khoảng ký tự nửa mở sang glyph và box gốc kể cả tổ hợp dấu. Block.origins ánh xạ từng ký tự chuẩn hóa tới khoảng chỉ số spans, khoảng rỗng cho khoảng cách hình học. Giữ ánh xạ hai chiều khi NFC, gộp khoảng trắng, tách ô. Dấu phân cách tổng hợp không làm nguồn. OCR sau này cung cấp cùng kiểu.
- Index.blocks được triển khai bằng ParsedDocument.index, là dictionary theo ID trong một tài liệu trỏ tới chính block và trang. Không lưu DB hoặc dùng chéo request.

## D2 · Đầu ra nội bộ
- Response.groups bắt buộc chính xác symptoms, medical_history, medications, allergies, test_times. Group.status là documented khi Group.items có ≥1 phần tử, not_mentioned khi rỗng. Cấm trường thừa, sai kiểu, JSON trùng khóa, thiếu nhóm.
- Item.value là chuỗi có nghĩa hiện diện trong nguồn, Item.assertion thuộc present, negated, uncertain, conflicting. Item.context giữ chủ thể, thời điểm và liều nguyên văn khi có, vắng thì null. Item.evidence gồm ≥1 cặp block_id, quote không rỗng theo thứ tự. Không nhận trang hay tọa độ từ mô hình.
- Grounded.groups giữ cùng năm key, mỗi mục chỉ có value và citation theo 003. Adapter hiển thị nguyên nghĩa, bảo toàn dấu phủ định, ngữ cảnh và tiền tố “Chưa chắc chắn” hoặc “Mâu thuẫn” nếu cần. Không nhân đôi phủ định. CLI giữ thêm dữ liệu có cấu trúc để chấm. Citation.document_id do service gắn, Citation.page lấy từ Index, Citation.source_text là chuỗi gốc khớp vùng. Citation.rect gồm left, top, right, bottom hữu hạn trong [0,1], tăng nghiêm ngặt theo hai trục, gốc trái trên viewport. Grounding trả danh sách span theo trang. Ở adapter API, nhiều khối chỉ hợp nhất nếu liên tiếp và cùng vùng đọc. Không có nguồn duy nhất thì từ chối cả kết quả.

## D3 · PostgreSQL

Giữ medical_extractions, FK RESTRICT và PK document_id, payload CHECK theo 003. Một migration Alembic đề xuất, không thêm bảng.

- Extraction.source mở CHECK thành mock hoặc gemini. Extraction.status giữ succeeded, failed, no_fixture (chỉ mock). Extraction.groups JSONB chỉ có khi succeeded, theo D2 Grounded.groups. Extraction.error_code chỉ khi failed, theo contract. Extraction.updated_at UTC lúc ghi.
- Extraction.pipeline_key TEXT nullable cho Mock cũ và mới, bắt buộc Real, SHA-256 của cấu hình chuẩn hóa gồm provider, model cấu hình, prompt digest, parser, pipeline, schema và tham số ảnh hưởng kết quả. Không chứa key bí mật. Digest PDF vẫn thuộc medical_documents. Không cache xuyên ID. Extraction.metadata_json JSONB nullable, Real thành công bắt buộc object có model yêu cầu, phiên bản trả về nếu có, version prompt/parser/pipeline/schema, elapsed_ms không âm, số lượt và token nếu có. Không lưu raw. Extraction.last_attempt JSONB nullable cho dữ liệu cũ, lưu nguồn, phiên bản, thời điểm và trạng thái thành công hoặc lỗi gần nhất kèm mã lỗi an toàn, tách khỏi kết quả giữ lại. CHECK ràng buộc source và tính hiện diện, ứng dụng kiểm nội dung.
- Nâng cấp giữ dữ liệu Mock với hai cột NULL. Kiểm trên DB trống và snapshot Mock tổng hợp. Hạ cấp chỉ khi không có Real, nếu có thì dừng và yêu cầu phương án bảo toàn dữ liệu được duyệt. Không xóa tự động.
