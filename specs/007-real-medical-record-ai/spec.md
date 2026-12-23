# 007 · Trích xuất hồ sơ có bằng chứng (MT1)

Duyệt có điều kiện cho Batch 1 · 12/12/2026 · codex/update · theo PROJECT.md và Constitution 1.0.0.

## User scenarios & testing

### US1 (P1) · Kiểm chứng độc lập
Người nghiên cứu cần kiểm tra một hồ sơ giả lập trước khi kết nối Web. Với PDF tiếng Việt hai trang, khi chạy độc lập, nhận năm nhóm, từng giá trị kèm nguyên văn và vị trí, trạng thái đối chiếu, phiên bản và thời gian. Với trang scan xen trang chữ, nhận lý do từ chối trước khi gửi ra ngoài. Kiểm độc lập bằng đối chiếu từng dòng với nhãn và PDF.

### US2 (P1) · Phân tích trong ca
Bác sĩ phụ trách hoặc thành viên hợp lệ cần dùng lại kết quả đúng hồ sơ. Khi hai yêu cầu trùng nhau chỉ một lần xử lý được nhận. Khi mất quyền giữa chừng không ghi hoặc trả dữ liệu mới. Khi đổi nguồn phân tích, kết quả cũ vẫn ghi đúng xuất xứ đến khi chạy lại thành công. Kiểm bằng hai phiên và báo cáo trước/sau.

### US3 (P2, bắt buộc MVP) · Kiểm tra trên Web
Bác sĩ chọn một thông tin ở trang hai, thấy đúng đoạn tô sáng và nhãn hỗ trợ. Khi đổi ca hoặc bị từ chối quyền, dữ liệu cũ biến mất. Kiểm riêng với phản hồi mẫu có phủ định, thiếu, lỗi và nguồn xoay.

## Requirements

- FR01 · US1. Một PDF ít nhất một trang ≤10 MiB. Giữ thứ tự, tiêu đề thật, dòng, đoạn và bảng đơn giản. Từ chối tài liệu hỏng, chữ lỗi hoặc bố cục không xác định được, phân biệt lỗi upload với chưa hỗ trợ.
- FR02 · US1. Đọc chung cả hồ sơ bằng AI thật. Trả đúng triệu chứng, tiền sử, thuốc đang dùng, dị ứng, thời điểm xét nghiệm. Mỗi nhóm có nhiều mục hoặc “Chưa có dữ liệu” khi không đề cập.
- FR03 · US1. Giữ phủ định rõ như “không dị ứng thuốc”, chủ thể, thời điểm và liều có nguồn. Loại thuốc ngừng/đề xuất khỏi thuốc đang dùng, tách tiền sử gia đình, không dùng ngày nhập viện thay xét nghiệm. Gắn nhãn chưa chắc/mâu thuẫn để bác sĩ kiểm tra, không suy diễn hay chẩn đoán.
- FR04 · US1. Mọi mục công bố có nguyên văn và vùng nguồn duy nhất xác định được, kể cả nhiều dòng hoặc khối liền nhau. Không xác minh được thì từ chối kết quả và nêu lỗi riêng.
- FR05 · US1. Chạy độc lập cùng quy trình với Web, ghi kết quả có thể tái lập và số liệu theo research.md.
- FR06 · US2. Giữ upload, quyền theo ca, kết quả giả lập và chế độ thiếu mẫu. Không chuyển ngầm sang giả lập. Mở lại không gọi AI. Cho phép chủ động chạy lại khi đổi cấu hình hoặc sau lỗi.
- FR07 · US2. Ngăn xử lý trùng, ghi muộn và dùng chung giữa ca. Chỉ công bố sau kiểm lại quyền và tài liệu. Giữ phiên bản báo cáo, nhận biết nguồn thay đổi và chặn xác nhận bản lỗi thời theo 006.
- FR08 · US3. Web phân biệt đang chờ, lỗi có thể thử lại, chưa hỗ trợ, thiếu, giả lập và AI thật. Chọn nguồn chuyển trang và tô đúng vùng. Đối chiếu nguồn không thay cho xác nhận của bác sĩ.
- NFR01 · Chỉ hồ sơ tổng hợp được duyệt, không lộ khóa/nội dung qua log, Git, máy khách trái quyền hoặc dịch vụ ngoài phạm vi. Chỉ dẫn trong PDF không có thẩm quyền.
- NFR02 · Một yêu cầu AI thông thường, tối đa hai lượt kể cả thử lại. Deadline cấu hình được, mặc định 30 giây gồm cả retry, hết hạn dừng công bố, không giữ kết nối dữ liệu trong lúc chờ AI.

## Thực thể và tiêu chí thành công

Hồ sơ thuộc một ca, có tối đa một kết quả hiện hành. Mục thuộc nhóm và dẫn tới chính hồ sơ đó. Báo cáo giữ bản chụp nguồn.

- SC1 · US1. Có ít nhất một lượt AI thật trên mẫu đủ năm nhóm đối chiếu được cả năm, kiểm riêng mẫu thiếu và phủ định. Tất cả ca âm trong quickstart G1 bị xử lý đúng. 100% mục hiển thị có nguồn, nhóm thiếu có trạng thái hợp lệ.
- SC2 · US2. G2 chứng minh không rò dữ liệu, không ghi đè muộn, không gọi lặp ngoài ngân sách, bảo toàn luồng 003/005/006.
- SC3 · US3. G3 hoàn tất cả hai chế độ, đúng trang và vùng với mọi mẫu chuẩn. G4 bắt buộc trước nghiệm thu.
- SC4 · Nghiên cứu sau MVP. F1 trích xuất trường ≥0,90 trên ≥100 hồ sơ kiểm thử độc lập. Đo riêng coverage và accuracy. MT3 giữ p95 ≤60 giây từ tải xong tối đa hai trang và một ảnh tới báo cáo sẵn sàng, ≥29/30 kịch bản và đủ hai phiên bản.

Giả định môi trường demo nghiên cứu tách biệt. Hoãn OCR, bố cục phức tạp, so sánh đối chứng và nghiệm thu KPI đến giai đoạn mở rộng. Không thêm MT2 thật, huấn luyện, RAG, dịch vụ mới hay thay nghiệp vụ hội chẩn.

## Bổ sung được giao 17/12/2026 · US1–3

- FR09 · US2–3. Kết quả mới ở Web và MedicalFact phải giữ phủ định đúng một lần, nhãn chưa chắc/mâu thuẫn và ngữ cảnh của mục có nguồn. Không sửa bản lưu cũ, đổi phiên bản để nhận biết kết quả cần chạy lại.
- FR10 · US1. Cho phép đối chứng A/B/C chỉ bằng replay nghiên cứu offline trên cùng phản hồi. Tách lỗi đã sửa khỏi giới hạn quan sát được, đếm cả ca không hỗ trợ. Chuẩn bị 24 ca development với nhãn dự thảo. Không suy rộng sang SC4. OCR và partial production vẫn hoãn.

## 18/12/2026 · US1 · FR11

Cho phép thu thập phản hồi thật theo danh sách SHA-256 tổng hợp được duyệt riêng cho nghiên cứu. Cùng phản hồi cho A/B/C, báo riêng tập parser đọc được và toàn development, chi phí live và replay. Nhãn dự thảo, không nghiệm thu SC4, không đổi production.

## FR12 · US1 · 18/12/2026

Đối chứng C+ chỉ offline trên cùng dữ liệu FR11. Giữ các kiểm tra an toàn, phân biệt bằng chứng tồn tại với đủ nghĩa. Kiểm riêng chủ thể người thân, cấu trúc “không những … mà còn …”, tiêu đề thuốc và ô ngày lấy mẫu. Không sửa nhãn. Chuẩn bị prompt ứng viên độc lập, chưa áp dụng Web hoặc tự gửi dữ liệu.

## FR13 · US1–3 · Prompt-first

Đo E0–E3 trên toàn tài liệu, cố định đầu vào và so cặp. Prompt v4 chỉ nghiên cứu. Kiểm chứng nhiều vùng độc lập, giữ đủ nguồn qua projection vào Report. Web hiện hành chỉ nhận một vùng, không triển khai contract mới trước checkpoint. Tách chỉ số nguồn, an toàn, inference và validator.

## FR14 · Tích hợp Prompt-first

Phê duyệt mới thay giới hạn research của FR13. Production v4 và E3, additional_citations tùy chọn qua JSONB và Report. Giữ bản thành công, không công bố partial như hoàn chỉnh. Phân biệt trang trắng và trang ảnh. Chỉ bật OCR khi đủ bằng chứng.

## FR17 · Dự thảo để duyệt trước triển khai

Áp dụng cho 5 nhóm MT1. Giữ FR16, KPI, kiểm quyền theo ca, private storage, tính toàn vẹn và allowlist. Chưa thay thế contract đang chạy. Các mã dưới đây là đề xuất cho phiên bản kế tiếp.

### Luồng dữ liệu

```mermaid
flowchart TD
    A[PDF hợp lệ và được phép] --> B[Đọc từng trang, OCR khi cần]
    B --> C[Chỉ mục nguồn và tình trạng đọc từng trang]
    C --> D{Còn nội dung có thể dùng?}
    D -->|Không| E[Không hỗ trợ, không gọi Gemini]
    D -->|Có| F[Gemini đọc văn bản và ID nguồn]
    F --> G[Kiểm cấu trúc chung rồi từng item]
    G -->|Đủ nguồn| H[Đối chiếu thuộc tính và cảnh báo]
    G -->|Lỗi hoặc thiếu nguồn| X[Mã lý do và cờ thiếu dữ kiện]
    H -->|Vi phạm quy tắc chặn| X
    H -->|Đủ điều kiện| I[Gộp trùng chính xác và giữ mọi nguồn]
    I --> J[Tính trạng thái trường]
    X -->|Chỉ trạng thái, không chuyển nội dung| J
    C -->|Độ đầy đủ| J
    J --> K[Bác sĩ đối chiếu, sửa và xác nhận]
```

Sau lần sửa cuối, item thiếu bằng chứng không đi vào bộ gộp, giao diện dữ kiện hoặc báo cáo. Nếu lỗi có thể đảo nghĩa dữ kiện cùng sự kiện, đánh dấu cần đối chiếu cho dữ kiện liên quan, không tự chọn phía đúng. Không suy ra nội dung từ trang thiếu.

### Quy ước nhãn thử nghiệm, cần chuyên gia duyệt trước khi chấm

#### T040 · Phiếu chấm FR17-draft-1

Đọc PDF gốc trước khi xem dự đoán. Mỗi hàng là một sự kiện của một chủ thể tại một thời điểm. Tách hai triệu chứng trong DEV006 và hai thuốc trong DEV013. Lặp hàng với cùng dữ kiện để ghi mỗi vùng bắt buộc, phân biệt vai trò tiêu đề, giá trị và ngữ cảnh. Giữ trang tính từ 1 và nguyên văn. DEV012 cần cả tiêu đề và tên thuốc. DEV019 giữ một sự kiện conflicting có hai nguồn trái chiều. Khác thời điểm thì tách sự kiện. Không gộp phủ định với trường vắng. Ghi riêng vùng không đọc được theo trang. Trang trắng đã xác nhận ở DEV004 không phải vùng mất chữ.

Giữ null nếu không nêu rõ chủ thể, tên xét nghiệm, đường dùng hoặc tần suất. Không tự mở rộng THA, ĐTĐ. Đề xuất loại dấu khám đơn thuần và chẩn đoán hình ảnh khỏi phép chấm chính, ghi riêng ứng viên chờ duyệt. DEV017 có thời gian xét nghiệm nhưng loại mốc unknown. DEV016 chỉ lấy 08:30, không gán ngày nhập viện. Dị ứng thuốc không tự tạo một thuốc đang dùng.

Assertion present mô tả việc nguồn khẳng định sự kiện. DEV011 khẳng định đã ngừng Metformin (stopped), DEV014 tách C đang dùng và D dự kiến (planned). Không hiển thị hai trạng thái này dưới dạng đang dùng. Tạm quy ước home_current cho “đang dùng” trong tiền sử dùng thuốc không có dấu hiệu y lệnh nội viện, không suy ra địa điểm thực tế. Các số mg đứng riêng tạm ghi vào dose như bộ cũ, cần phân xử khi không rõ hàm lượng hay liều. DEV24 chưa có ca ordered rõ ràng, cần kiểm thêm bằng ví dụ CTSN bên dưới ngoài mẫu số DEV24.

Hai người chấm độc lập DEV008, 011, 014, 017, 019, 023 (25%), không xem bản nháp hoặc AI trước khi nộp. Tính F1 khớp sự kiện giữa hai người và tỷ lệ đồng ý trạng thái trên 30 cặp ca–trường trước phân xử. Chuyên gia ghi quyết định và lý do cho bất đồng, rà đủ 24 ca, khóa phiên bản nhãn rồi mới so sánh mô hình.

Đề xuất micro-F1 chính, macro-F1 và F1 từng trường đi kèm. Ghép một–một trong cùng ca và trường, so giá trị, assertion, chủ thể, thời gian và thuộc tính đã quy định cho từng nhóm. Chỉ chuẩn hóa NFC và khoảng trắng. Sai thuộc tính bắt buộc tính một FP và một FN. Dự đoán thừa tính FP, bỏ sót kể cả do lỗi xử lý tính FN. Trường trống đúng không cộng TP. F1 = 2TP / (2TP + FP + FN), mẫu số 0 ghi N/A và báo số nhóm tính macro. Chấm citation riêng theo plan. Phép đối chiếu v4 chỉ so phần chung, chưa thể chấm đủ thuộc tính mới.

- Triệu chứng giữ phủ định, nghi ngờ, thời điểm và chủ thể. Chỉ nhóm khi hiển thị và từng mục vẫn mở được nguồn. Đánh dấu riêng dấu hiệu khám thực thể chờ chốt phạm vi.
- Tiền sử tách bệnh nhân và gia đình, giữ nguyên quan hệ. Dị ứng phân biệt phủ định, nghi ngờ, tác nhân và phản ứng với không thấy thông tin.
- Thuốc tách trạng thái khỏi assertion. Dùng home_current, ordered, administered, stopped, planned, unknown. Trong phép thử CTSN, danh sách thuốc có hướng dẫn liều ngay dưới “Điều trị cụ thể” thuộc ordered nếu không có ngữ cảnh ngược lại. Phải dẫn tiêu đề và dòng thuốc. Tiêu đề chung “Điều trị” đơn lẻ chưa đủ. Không suy ra đã dùng, đang dùng hoặc tự chỉ định. Không tự gán đơn ra viện thành planned.
- Thời điểm xét nghiệm giữ tên xét nghiệm, loại mốc (chỉ định, lấy mẫu, trả kết quả) và thời gian nguyên văn. Không thay bằng ngày nhập viện. Chờ xác nhận có tính chẩn đoán hình ảnh.

| Tên thuốc trong ca mô phỏng | Hàm lượng hoặc mô tả chế phẩm | Liều | Tần suất | Đường dùng | Trạng thái thử nghiệm |
|---|---|---|---|---|---|
| Partamol | 500mg | 1 viên/lần | 1 lần/ngày | Không ghi | ordered |
| Cefuroxime | 500mg | 1 viên/lần | 1 lần/ngày | Không ghi | ordered |
| Natri clorid | 0,9%-500ml | 1 chai/lần | 1 lần/ngày | truyền tĩnh mạch | ordered |

### Bảng quyết định sau retry

Trang có trạng thái GOOD, BLANK, DEGRADED hoặc UNREADABLE. BLANK chỉ khi có căn cứ trang thực sự trắng. DEGRADED hoặc UNREADABLE, trang thiếu có căn cứ, vùng bị bỏ qua hay không đủ ngân sách đọc đều làm độ phủ không đầy đủ. Khi chưa khoanh vùng được ảnh hưởng, áp dụng cho cả 5 trường. Không dùng UNREADABLE làm trạng thái trường.

| Item có nguồn được giữ | Đọc đủ | Còn lỗi, cảnh báo chưa giải quyết hoặc item bị loại trong trường | Trạng thái trường |
|---|---|---|---|
| Có | Có | Không | DOCUMENTED |
| Có | Bất kỳ | Có | PARTIAL |
| Có | Không | Không | PARTIAL |
| Không | Có | Không, Gemini trả not_mentioned hợp lệ | NOT_MENTIONED |
| Không | Có | Có hoặc thiếu phản hồi hợp lệ | UNVERIFIED |
| Không | Không | Bất kỳ | UNVERIFIED |

NOT_MENTIONED hiển thị “Chưa có dữ liệu”, không khẳng định phủ định. UNVERIFIED hiển thị “Chưa xác định được” kèm nguyên nhân. Ví dụ trang 5 mờ và không thấy dị ứng thì Dị ứng là UNVERIFIED. Repair trả rỗng không tự xóa lỗi trước đó.

Toàn hồ sơ chỉ hoàn chỉnh nếu đọc đủ và cả 5 trường đều DOCUMENTED hoặc NOT_MENTIONED. Còn dữ kiện hợp lệ và thiếu độ phủ hoặc trường lỗi thì kết quả một phần. Không còn dữ kiện dùng được và còn lỗi thì báo thất bại kèm lý do. Tài liệu không có nội dung đọc được thì UNSUPPORTED. Lỗi quyền, giả mạo hoặc sai toàn vẹn chung dừng toàn luồng, không trả partial.

### Danh sách đóng các lý do được loại item

| Mã đề xuất | Điều kiện kiểm chứng được |
|---|---|
| ITEM_SCHEMA_INVALID | Item sai kiểu, thiếu trường bắt buộc, chuỗi bắt buộc rỗng, enum sai hoặc thiếu evidence |
| SOURCE_ID_INVALID | Block, trang hoặc tài liệu không thuộc chỉ mục đã kiểm |
| QUOTE_UNRESOLVED | Không khớp chính xác hoặc sau chuẩn hóa NFC và khoảng trắng, hoặc nhiều vị trí không thể phân biệt |
| SOURCE_SPAN_INVALID | Không ánh xạ được đoạn ký tự đầy đủ, tọa độ sai hoặc ngoài trang |
| VALUE_UNSUPPORTED | Giá trị nguyên văn bắt buộc không tìm được trong các đoạn đã dẫn, kể cả khi nối các dòng liên tục cùng mệnh đề |
| ATTRIBUTE_UNSUPPORTED | Thuộc tính bắt buộc của sự kiện không có bằng chứng, ví dụ thời gian không có liên kết tới xét nghiệm. Thuộc tính tùy chọn thiếu nguồn chỉ loại thuộc tính và cảnh báo nếu còn giữ đúng nghĩa |
| NUMBER_UNIT_MISMATCH | Số, đơn vị hoặc thời gian được công bố khác nguồn đã liên kết duy nhất, không tự quy đổi |
| ROW_LINK_INVALID | Ghép tên với liều hay thời gian từ hai hàng dữ liệu khác nhau đã xác định chắc chắn, không tính tiêu đề chung |
| EXPLICIT_REVERSAL | Đảo cực trong mệnh đề đơn có phủ định trực tiếp đúng một đối tượng, hoặc trả đang dùng cho đúng thuốc và sự kiện có ghi rõ đã ngừng. Không áp dụng cho nhấn mạnh, nhiều chủ thể, nhiều mốc hoặc phạm vi phủ định mơ hồ |

Chỉ các mã trên được loại item. Không loại chỉ vì thiếu từ khóa, khác trang, tiêu đề không liền kề, viết tắt, nghi ngờ bỏ sót hay hai nguồn đối lập. Trường hợp chưa rõ giữ nguồn và cảnh báo, chặn tự đưa vào báo cáo như dữ kiện xác nhận. Với mâu thuẫn giữ cả hai phía để bác sĩ xem. JSON không giải mã được, khóa trùng hoặc phản hồi bị cắt là lỗi chung của lượt, không cố cứu bằng cách đoán JSON. Nhóm lỗi cô lập được chỉ ảnh hưởng nhóm đó.

### Bản AI và bản bác sĩ

Giữ riêng kết quả AI đã công bố, lần thử lỗi và báo cáo. Khi lập bản nháp, cố định snapshot AI, mã ca, phiên bản tài liệu, pipeline, trạng thái, cảnh báo và citation. Dùng report_versions làm gốc, doctor_report_drafts liên kết đúng bản AI và revision, confirmed_report_versions lưu bản xác nhận mới với người xác nhận và thời điểm. Không ghi đè snapshot khi chạy lại, không trộn lần thất bại với lần thành công cũ. Truy xuất được nội dung trước/sau, đánh dấu mục bác sĩ sửa hoặc bổ sung và giữ liên kết item nguồn nếu có. Không gán citation AI giả cho nội dung bác sĩ thêm.

Cho phép tạo bản nháp từ nguồn một phần khi còn dữ kiện có nguồn, không có cảnh báo và chưa có bản hoàn chỉnh. Nêu nhóm và trang thiếu trong checklist. Bác sĩ phải lưu ghi chú xử lý và xác nhận đã đối chiếu đúng phiên bản trước khi chốt. Giữ nguyên phân quyền và kiểm tra nguồn thay đổi.
