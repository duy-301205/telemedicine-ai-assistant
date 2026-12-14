# Phiếu rà soát chuyên gia · Feature 007

## Mục đích và phạm vi

MT1 trích xuất thông tin có bằng chứng để bác sĩ chuẩn bị hội chẩn. Bác sĩ chịu trách nhiệm diễn giải và xác nhận. AI không chẩn đoán, chỉ định điều trị hoặc thay thế bác sĩ. Bộ hồ sơ này dùng HS001 tổng hợp và tập trung vào cách giữ nguyên nghĩa của nguồn.

Phiên bản kỹ thuật được đưa ra rà soát gồm Gemini 3.5 Flash-Lite, `extraction_v3`, `mt1-v1`, `pdf-layout-v2` và `d2-v1`. [Validator](../../backend/app/modules/extraction/real_ai/validation.py) · [Kiểm tra mục trùng](../../backend/app/modules/extraction/real_ai/pipeline.py) · [Prompt](../../backend/app/modules/extraction/real_ai/prompts/extraction_v3.txt)

## Quy tắc hiện hành

Ví dụ dưới đây là tình huống rà soát trên nguồn giả lập. Quy tắc nhận đầu vào là item, assertion, context và các quote đã được grounding. Vi phạm làm từ chối kết quả. Quy tắc theo nguồn dùng so khớp văn bản và cấu trúc, có giới hạn khi câu mơ hồ.

| Rule ID và nhóm | Điều kiện và mục đích | Ví dụ nguồn, kết quả mong muốn và ca từ chối | Giới hạn hiện hành |
|---|---|---|---|
| `VALUE_NOT_SUPPORTED` · Tất cả | Giá trị sau chuẩn hóa phải xuất hiện như cụm có ranh giới từ trong mệnh đề được dẫn. Giá trị có thể bỏ từ phủ định đầu cụm để kiểm tra tiếp assertion. | “Ho khan 3 ngày” → giữ “ho khan”. Từ chối “ho có đờm”. | Chưa công nhận từ đồng nghĩa hoặc diễn giải. |
| `CONTEXT_NOT_SUPPORTED` · Tất cả | Từng trường chủ thể, thời điểm, liều khác null phải xuất hiện trong quote. Có thể nối quote ở chỗ xuống dòng khi hai vùng chạm đúng cuối và đầu block kế tiếp, cùng trang và đoạn. | “Chóng mặt từ” ↵ “ngày 01/12” → giữ thời điểm qua hai quote. Từ chối việc tự điền “Bệnh nhân” khi quote chỉ ghi tên thuốc hoặc giờ lấy mẫu. | Khớp chuỗi trong tập quote chưa bảo đảm vai trò ngữ nghĩa đúng khi nhiều mệnh đề cùng chứa một cụm. |
| `POLARITY_MISMATCH` · Triệu chứng, dị ứng | So dấu hiệu phủ định đứng trước giá trị trong cả đoạn dẫn và mệnh đề gốc, gồm câu xuống dòng đủ điều kiện nối. | “Không sốt” → sốt với `negated`. “Không ghi” ↵ “nhận dị ứng thức ăn” giữ nguyên cách ghi nguồn. Từ chối gắn `present` hoặc cắt quote mất chữ “không”. | Dò từ khóa “không”, “chưa”, “phủ nhận”. Chưa phân tích đầy đủ phủ định kép, phạm vi liệt kê hoặc độ chắc chắn. |
| `CONFLICT_EVIDENCE_REQUIRED` · Triệu chứng, dị ứng | Assertion `conflicting` cần cả nguồn dương tính và âm tính, trong quote và mệnh đề gốc. | Hai ghi nhận “Có sốt” và “Không sốt” về cùng nhận định → có thể giữ mâu thuẫn để bác sĩ kiểm tra. Từ chối `conflicting` khi chỉ có một phía. | Chuyên gia cần tách mâu thuẫn thực sự khỏi thay đổi theo thời gian hoặc chủ thể. |
| `CONFLICT_ASSERTION_REQUIRED` · Triệu chứng, dị ứng | Khi nguồn có cả hai chiều, validator yêu cầu `conflicting`. Với item `present` hoặc `negated`, kiểm tra polarity có thể báo lỗi trước. | Cùng item dẫn “Có sốt” và “Không sốt” mà gắn `uncertain` → từ chối. | `uncertain` là giá trị schema. Chưa có quy tắc nhận biết toàn bộ ngôn ngữ không chắc chắn. |
| `MEDICATION_ROW_MISMATCH` · Thuốc | Tất cả quote trỏ vào bảng của một item phải cùng bộ trang–bảng–hàng. | Ô “Thuốc A”, “5 mg”, “1 lần/ngày” cùng hàng → giữ riêng ba quote. Từ chối lấy liều ở hàng kế bên. | Giới hạn ở bố cục bảng parser nhận diện được. |
| `MEDICATION_NOT_CURRENT` · Thuốc | Quote cần dấu hiệu đang dùng. Từ khóa ngừng, dừng, đề xuất hoặc chưa dùng trong ngữ cảnh nguồn hoặc hàng khiến mục bị từ chối. | “Thuốc A · Đang dùng” → giữ. “Đã ngừng” hoặc “Đề xuất dùng” → từ chối đưa vào thuốc đang dùng. | Dò các từ khóa hiện có, có thể từ chối nhầm khi một đoạn gồm nhiều thuốc và nhiều trạng thái. |
| `FAMILY_SUBJECT_REQUIRED` · Tiền sử | Khi block hoặc đề mục liên quan có dấu hiệu tiền sử gia đình, yêu cầu chủ thể gia đình. Chủ thể cũng phải được quote hỗ trợ. | “Cha có tiền sử hen” → ghi chủ thể cha. Từ chối gán cho bệnh nhân hoặc bỏ chủ thể. | Danh sách từ chỉ quan hệ gia đình hữu hạn, đề mục chung có thể gây từ chối bảo thủ. |
| `TEST_TIME_NOT_SUPPORTED` · Xét nghiệm | Mốc phải có chữ số và nằm cùng mệnh đề trong một quote có dấu hiệu xét nghiệm hoặc lấy mẫu. Loại mệnh đề có từ khóa nhập viện, kê đơn, xuất viện. | “Lấy mẫu xét nghiệm lúc 08:30” → giữ. “Nhập viện lúc 07:45” → từ chối dùng làm giờ xét nghiệm. | Danh sách từ khóa hữu hạn. Giờ tiếp nhận thường bị loại vì thiếu ngữ cảnh xét nghiệm. Quy tắc chưa giải được mọi trường hợp hai mốc nằm trong cùng câu. |
| `DUPLICATE_ASSERTION_CONFLICT` · Tất cả | Mục cùng giá trị và context chuẩn hóa nhưng assertion khác nhau bị từ chối. Mục cùng assertion được gộp và giữ các quote riêng. | Hai mục sốt cùng ngữ cảnh với hai assertion ngược nhau → từ chối kết quả mâu thuẫn chưa biểu diễn đúng. | Chưa gộp gần trùng, từ đồng nghĩa hoặc mục có context khác nhau. |

Schema yêu cầu đủ năm nhóm. Nhóm `documented` phải có item, nhóm `not_mentioned` phải rỗng. Quy tắc này kiểm cấu trúc, chưa chứng minh tài liệu thật sự không nhắc đến nhóm đó. Pipeline từ chối retry đổi nhóm có item lỗi thành `not_mentioned`. `SOURCE_NOT_VERIFIED` là lỗi grounding khi quote, block hoặc tọa độ không hợp lệ. Các vùng nguồn rời giữ riêng theo citation. [Schema](../../backend/app/modules/extraction/real_ai/extraction_schema.py) · [Grounding](../../backend/app/modules/extraction/real_ai/grounding.py)

## Hồ sơ HS001

Replay dùng nguyên phản hồi Gemini thật thứ hai với `extraction_v3`, qua đầy đủ schema, semantic và grounding. **18 item, đủ 12/12 thông tin cốt lõi, 26/26 citation khớp khi đọc lại vùng bằng PDFium**. Lượt live mất 8.156 ms, 7.115 token tổng. Replay mất 437 ms và 0 request mới. Đây là bằng chứng kỹ thuật trên một mẫu tổng hợp.

| Nhóm | Kết quả và điểm cần rà |
|---|---|
| Triệu chứng | Ho khan, khó thở khi gắng sức, mệt mỏi; không sốt, không đau ngực. “Ho” thêm mô tả rải rác trong ngày. “Khó thở” có nguồn mô tả rõ hơn khi đi bộ hoặc leo cầu thang. Đây là hai item gần trùng có ngữ cảnh bổ sung, cùng hai thực thể với các mục trước. Nếu ground truth dùng đơn vị thực thể và ghép một–một, đếm riêng hai hàng có thể làm giảm Precision. Cần chốt đơn vị đánh giá trước khi tính. |
| Tiền sử | Tăng huyết áp 5 năm, đái tháo đường típ 2 trong 3 năm. Có thêm chưa từng phẫu thuật và hen phế quản của cha. Chuyên gia xác nhận chủ thể và cách diễn đạt phủ định. |
| Thuốc | Amlodipine 5 mg một lần/ngày, Metformin 500 mg hai lần/ngày, cùng trạng thái đang dùng. Aspirin đã ngừng được loại. Liều và tần suất có quote ở các ô riêng. |
| Dị ứng | Penicillin, nổi mề đay và cụm “không ghi nhận dị ứng thức ăn”. Cần xác nhận cách biểu diễn mề đay là biểu hiện, cũng như ranh giới giữa ghi nhận phủ định, không được đánh giá và nhóm thiếu dữ liệu. |
| Xét nghiệm | Công thức máu 08:30 và glucose máu 08:45 ngày 12/12/2026. Giờ tiếp nhận 07:45 được loại. Xác nhận hiển thị đây là thời điểm lấy mẫu. |

Bằng chứng cục bộ nằm trong `research/medical_record/experiments/HS001/`. Đối chiếu `ground-truth.json`, `semantic-replay-2.json`, `semantic-replay-2.citation-check.json` và `semantic-remediation-comparison.md`. Hai tệp `semantic-live-*.diagnostics.json` giữ phản hồi gốc và metadata. Chỉ chia sẻ theo phạm vi được phép.

## Phiếu chuyên gia

Trạng thái được chọn cho mỗi hàng gồm **Chấp nhận**, **Cần điều chỉnh**, **Không chấp nhận**, **Chưa đủ thông tin để đánh giá**.

| Nhóm cần xác nhận | Tình huống cần rà | Trạng thái | Nhận xét hoặc ví dụ cần bổ sung |
|---|---|---|---|
| Triệu chứng và bất định | Khẳng định, phủ định, ngôn ngữ chưa chắc chắn, câu xuống dòng | | |
| Tiền sử và chủ thể | Cá nhân, gia đình, chủ thể không xuất hiện trong quote | | |
| Thuốc | Đang dùng, đã ngừng, đề xuất; liều và tần suất ở ô riêng | | |
| Dị ứng | Dị ứng, biểu hiện, “không ghi nhận” và nhóm chưa có dữ liệu | | |
| Xét nghiệm | Thời điểm lấy mẫu và tiếp nhận, hai mốc trong cùng văn bản | | |
| Trùng và mâu thuẫn | Hai mục gần trùng của HS001, các nguồn đối nghịch, diễn tiến theo thời gian | | |
| Bằng chứng và nhãn | Nguyên văn, trang, vùng, ground truth và các chi tiết ngoài nhãn cốt lõi | | |

- Người rà soát ____________________
- Vai trò và chuyên môn ____________________
- Ngày rà soát ____________________
- Phiên bản rule set và SHA được rà ____________________
- Kết luận và điều kiện duyệt ____________________
