# MT1 · Hồ sơ tổng hợp

Research CLI dùng pipeline MT1 chung. Chỉ đăng ký dữ liệu hư cấu đã được người dùng duyệt gửi Cloud. Không đưa dữ liệu, kết quả hoặc khóa vào Git. Xem [lệnh chạy PowerShell](../../specs/007-real-medical-record-ai/quickstart.md#g1--milestone-a).

## Chuẩn bị mẫu

Trong datasets/development/ đặt 5–10 PDF chữ tiếng Việt ở pdfs/ và nhãn cùng tên gốc ở ground_truth/ (.json). Mỗi hồ sơ một PDF tối đa 10 MiB. Kiểm cả hồ sơ dài và thông tin ở trang cuối. Giới hạn hai trang và một ảnh áp dụng khi đo p95 MT3. Nên có phủ định, nhiều thuốc và bảng kẻ ô, thiếu nhóm, văn bản lặp, dị ứng, nhiều xét nghiệm và mâu thuẫn. Thử riêng scan và lỗi. Nhãn theo [protocol](../../specs/007-real-medical-record-ai/research.md) gồm nhóm, giá trị, assertion, ngữ cảnh, trang, nguyên văn, thiếu và vùng chuẩn nếu có. Dành riêng validation/ và test/ cùng cấu trúc. Không chuyển mẫu phát triển hoặc biến thể vào test độc lập. Lưu đầu ra cục bộ trong experiments/.

## Đăng ký thủ công hồ sơ tổng hợp

1. Người dùng kiểm nguồn gốc tổng hợp, đọc cả lớp text và hình, loại định danh và xác nhận cho phép gửi nội dung mẫu tới Cloud. Nếu không chắc, không đăng ký. Hash chỉ kiểm tính toàn vẹn.
2. Tại thư mục này dùng PowerShell `(Get-FileHash -Algorithm SHA256 -LiteralPath ./datasets/development/pdfs/full.pdf).Hash.ToLowerInvariant()` trên đúng bản đã duyệt.
3. Tạo hoặc bổ sung phần tử vào manifest.local.json cục bộ theo dạng dưới đây. Thay chuỗi minh họa bằng digest thật của mẫu đã duyệt. Không đăng ký tự động từ upload.

~~~json
{"version":1,"documents":[{"sha256":"<64 ký tự hex thường>","synthetic_confirmed":true,"cloud_approved":true}]}
~~~

4. Cấu hình MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST bằng đường dẫn tuyệt đối phía server và CLI, chỉ người quản lý được ghi. Pipeline kiểm lại trước mỗi request, kể cả retry. Thiếu file, sai schema, trùng digest, thiếu xác nhận hay hash lạ đều chặn gửi. Xóa mục để thu hồi, duyệt lại khi PDF thay đổi. Tạo manifest chỉ ghi nhận phê duyệt. Chạy CLI mới bắt đầu xử lý.

## Đối chứng semantic-abc-v2 · chỉ offline

Mốc trước sửa là 135f39f41bfcd1a98aebacf3d984b418d1d0ab03 trên codex/update cộng hai thay đổi chẩn đoán cục bộ ở provider.py và test_gemini_extraction.py. Sau sửa dùng mt1-v2 để vô hiệu hóa reuse của mt1-v1. Không sửa kết quả cũ. Giữ gemini-3.5-flash-lite, extraction_v3, pdf-layout-v2, d2-v1. Không có tùy chọn đổi validator trong ứng dụng.

Từ thư mục backend với môi trường dev đã đồng bộ theo uv.lock, chạy PowerShell. Lệnh tạo tập chỉ dùng cho checkout mới, từ chối ghi đè thư mục đã có. Chọn tên file kết quả mới cho mỗi lần chạy.

~~~powershell
$env:PYTHONPATH = (Get-Location).Path
$r = '../research/medical_record'
.\.venv\Scripts\python.exe "$r/scripts/prepare_dev.py"
.\.venv\Scripts\python.exe "$r/scripts/benchmark_semantic.py" --mock --out "$r/experiments/dev-smoke.json"
.\.venv\Scripts\python.exe "$r/scripts/benchmark_semantic.py" --hs001 --out "$r/experiments/hs001-smoke.json"
.\.venv\Scripts\python.exe "$r/scripts/benchmark_semantic.py" --replays "$r/experiments/mt1-24-live" --out "$r/experiments/dev-recorded-score.json"
~~~

- datasets/development/mt1-24/ chứa manifest và các cặp DEV001–024.pdf/.json. Đây là 24 ca tổng hợp ngắn, gồm 4 native (có trang trắng), 3 polarity, 3 family, 4 medication, 3 lab, 2 viết tắt/mâu thuẫn, 3 scan và 2 hybrid. Nhãn draft có nhóm, giá trị, assertion, subject/time/dose, trang, quote và nhóm thiếu. Chưa có vùng chuẩn do chuyên gia duyệt. Không đưa các ca hay biến thể vào test độc lập. Manifest này không cấp quyền cloud.
- --mock dùng phản hồi tổng hợp có lỗi chủ ý để kiểm công cụ. Không suy ra chất lượng model. --hs001 cần PDF và artifact cục bộ HS001/semantic-live-2.diagnostics.json đã có, chỉ kiểm quyết định từng mục do nhãn cũ khác định dạng. --replays dùng DEVnnn.diagnostics.json lưu từ research CLI trong experiments, không tự tạo phản hồi. HS001 dùng chế độ legacy một response đầy đủ. Với --replays, kiểm hash PDF, model, prompt, parser, schema, version và pipeline_key hiện hành (low, 45 giây, retry 1). Riêng experiments/mt1-24-live dùng manifest.local.json cô lập trong thư mục này, nơi khác dùng manifest nghiên cứu gốc. Chỉ so phản hồi đầu tiên đạt schema trước repair ngữ nghĩa. Không có phản hồi vẫn tính lỗi provider. Trường live đếm mọi request đã ghi kể cả repair và chỉ cộng usage quan sát được. summary tính toàn tập, readable tính ca parser đọc được, comparable chỉ tính ca có output hợp lệ để xét validator. Không dùng API key, không gửi request. Thiếu file ghi missing_replay, không tính F1 khi thiếu. Sai quyền hoặc artifact không khớp dừng cả lệnh. File đầu ra tạo mới trong experiments, không chứa raw.
- Cùng PDF, parse một lần, cùng raw và schema, grounding từng evidence cho mọi cấu hình. A chạy validate_item hiện hành và kiểm assertion trùng. B chỉ schema và grounding. C thử nguyên văn value/context trong nguồn có nối dòng liền kề và kiểm assertion trùng. C chưa được duyệt chuyên môn. Không thay prompt hoặc retry trong so sánh này.
- Kết quả từng mode ghi hash PDF, nhãn, raw, group/index, rule_id và quyết định từng mục. Để quy lỗi, tiếp tục kiểm cả mục sau lỗi đầu tiên. success yêu cầu cả hồ sơ đạt ở tầng validator trước adapter, không đồng nghĩa Web thành công. Không repair, không partial. Tất cả hồ sơ nằm trong mẫu số, kể cả unsupported. Thời gian p50/p95 theo nearest rank gồm parse dùng chung và replay nội bộ, không có mạng, DB hay UI.
- So khớp fact một-một theo nhóm, NFC, gộp khoảng trắng, assertion và context, gộp duplicate cùng key theo pipeline. Hồ sơ bị loại không tạo TP, mọi nhãn mất tính FN. Báo micro, từng nhóm và macro trên nhóm xác định được F1. False acceptance/rejection tính trên ứng viên đã grounding sai/đúng trước quyết định semantic, bao gồm cả ứng viên trong hồ sơ bị loại. citation_exact_rate so trang và nguyên văn của toàn bộ evidence với nhãn đúng trên mục giữ sau quyết định toàn hồ sơ, citation_coverage đo có nguồn đã grounding trên mục giữ. Không thay thế chấm đúng vùng, kiểm ảnh gốc hay đánh giá chuyên gia. Mẫu số rỗng ghi null.
- Trước đánh giá thật phải duyệt nhãn, dữ liệu và quyền gửi riêng. Không dùng số liệu dev như kết quả SC4.

## FR12 · semantic-abc-plus-v1

Dùng lệnh --replays ở trên với tên output mới. Script chạy thêm C+ từ semantic_candidate.py, chỉ trong research. C+ lấy A làm nền và giữ thủ tục chặn duplicate. Hai ngoại lệ hẹp cần nguyên mệnh đề xác định cấu trúc nhấn mạnh hoặc chủ thể người thân. REVIEW_* không công bố tự động. Yêu cầu đúng bằng chứng trạng thái thuốc và quan hệ liều, hoặc nhãn xét nghiệm với thời điểm ở hai ô liền nhau cùng hàng. Không thêm nguồn vào response. Thử riêng trường hợp đủ hai vùng vì adapter D2 có thể không gộp được.
Kết quả chính vẫn strict. normalized là phép đối chứng hậu nghiệm loại phần lặp nguyên vẹn của dose ở cuối tên thuốc hoặc time trùng value ở test_times. Giữ các trường còn lại. evidence_complete_rate là proxy khớp fact theo quy ước phụ và đầy đủ trang/quote theo nhãn draft trên tập mục giữ. Không thay đánh giá chuyên gia.
FR11 chốt low/45 giây sau các thử nghiệm timeout, để cố định replay theo đúng pipeline_key. Quick test cũ dùng mặc định/30 giây, lượt full ghi minimal mặc định/45 giây. Không có cặp thí nghiệm chứng minh cấu hình nào tốt hơn. extraction_v4_candidate.txt chỉ là văn bản đề xuất, không được tải vào runtime. Xem experiments/mt1-24-live/candidate-review.md và candidate-scope.md cục bộ.

## FR13 · Replay prompt-first offline

Từ backend có môi trường Python của dự án và artifacts cục bộ FR11–13, chạy `.\.venv\Scripts\python.exe ..\research\medical_record\scripts\compare_prompt.py` với PYTHONPATH trỏ đến đường dẫn tuyệt đối của backend. JSON ra stdout. Không chạy lại collect. Cần manifest, mt1-24-approval.md, mt1-24-live/{abc-plus-final.json,*.diagnostics.json,manifest.local.json}, mt1-prompt-first/DEV*.json và dataset mt1-24. Không đưa raw vào Git.

E0/E1 dùng v3, E2/E3 dùng v4. Validator tương ứng A/C+ đóng băng. Chỉ chọn response đầy đủ hợp schema đầu tiên. So sánh các quyết định v3 với bản lưu. Đo trước adapter, kiểm projection riêng. Mẫu paired loại thiếu response ở một trong hai vòng. Mẫu 18 và 24 giữ cả lỗi, tính FN cho mọi nhãn bỏ sót. Macro trung bình F1 nhóm. Normalized chỉ bỏ liều hoặc giờ lặp. Điểm completeness cần đúng fact normalized và đúng toàn bộ quote/page. Không dùng chỉ số này thay thẩm định ngữ nghĩa.

## FR14 · v4 và OCR

Từ backend với PYTHONPATH như FR13, chạy Python trên ../research/medical_record/scripts/replay_production.py. Script chỉ replay từ cache, kiểm digest, payload và response, qua pipeline, adapter, kiểm tra service, API và MedicalFact. Sử dụng đúng 18 bản v4 và 6 hồ sơ trong experiments/ocr-fr14. Không chạy lại fr14_trial.py. Phê duyệt chỉ áp dụng cho một lượt đã thực hiện, kể cả retry. Cache và manifest không đưa vào Git.

Spike cục bộ dùng python:3.12-slim với tesseract-ocr, tesseract-ocr-vie và time. Dùng ocr_samples.py --render để tạo mẫu synthetic, gắn riêng experiments/ocr-fr14 vào /data, chạy ocr_spike.py trong container với network none, cpus 1, memory và memory-swap đều 512m, OMP_THREAD_LIMIT=1. Lưu stdout thành results.jsonl. Chạy ocr_samples.py để đo CER, WER, box có mực và tỷ lệ pixel tối nằm trong hợp các box. Giữ cache gốc riêng khi tái đo.

OCR production chỉ bật khi máy có tesseract và vie và MT1_OCR=tesseract-vie. Mặc định tắt. Từng trang ảnh được render 200 DPI, OCR qua stdin/stdout, giới hạn cạnh 4000, 5 triệu pixel render, tổng ảnh nguồn 12 triệu pixel/trang và timeout subprocess 10 s. Không có file bệnh án tạm. Chặn crop không hỗ trợ, scan không đọc được, vùng ảnh lớn lẫn chữ cùng trang. Không có căn cứ ghép ảnh cùng trang với native. Ánh xạ tọa độ không chứng minh nội dung OCR đúng. Đo tổng RSS của worker và OCR trên staging trước khi bật demo.
