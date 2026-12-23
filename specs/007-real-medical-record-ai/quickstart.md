# Quy trình kiểm chứng sau triển khai

Đang làm trên codex/update. Trước mọi script Spec Kit cho 007 trong PowerShell đặt biến phạm vi phiên sau để tránh feature.json đang trỏ 006.

~~~powershell
$env:SPECIFY_FEATURE_DIRECTORY='specs/007-real-medical-record-ai'
$env:SPECIFY_FEATURE='007-real-medical-record-ai'
$env:SPECIFY_FEATURE_NO_PERSIST='1'
~~~

## G1 · Milestone A

Python 3.12 và uv tại backend, sau T001 chạy uv sync --locked. Sau từng task chạy uv run --locked pytest -q tests/test_real_ai.py -k parser (đổi bộ lọc thành gemini, grounding hoặc pipeline theo task, kiểm thực sự thu thập test). Dùng SDK giả và chặn network. Fixture tổng hợp có nhãn gồm tiếng Việt NFC/NFD, hai trang, nhiều thuốc và liều, phủ định, gia đình, ngày nhập viện, nhiều xét nghiệm, mâu thuẫn, thiếu, bảng, crop/rotation. Kiểm biên 10 MiB, quá giới hạn, ba trang, lỗi, scan/mixed, quote trùng hoặc sai khối, vùng rời, injection, quota, timeout và số HTTP attempts.

Smoke riêng ngoài CI. Chỉ sau khi duyệt mẫu, điều khoản, quota và cấu hình P2 trong môi trường local. Từ root dùng PowerShell, PYTHONPATH chỉ áp dụng cho tiến trình chạy và được khôi phục, không sửa sys.path trong script.

Nạp GEMINI_API_KEY từ môi trường được quản lý hoặc dùng `uv run --env-file .env.local` trong ví dụ dưới đây khi có tệp cấu hình cục bộ. Backend settings và CLI đọc biến môi trường tiến trình, không tự nạp .env.local. Biến đã có trong PowerShell ưu tiên hơn tệp do uv nạp. Đặt GEMINI_MODEL theo model đã xác minh và đặt MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST thành đường dẫn tuyệt đối tới manifest đã duyệt. JSON xuất vào experiments đã được Git bỏ qua và CLI từ chối ghi đè tệp tồn tại.

~~~powershell
$oldPath = $env:PYTHONPATH
$oldProvider = $env:MEDICAL_RECORD_AI_PROVIDER
$oldRetries = $env:MEDICAL_RECORD_AI_MAX_RETRIES
try {
  $env:PYTHONPATH = (Resolve-Path backend).Path
  $env:MEDICAL_RECORD_AI_PROVIDER = 'gemini'
  $env:MEDICAL_RECORD_AI_MAX_RETRIES = '0'
  uv run --project backend --locked python -m research.medical_record.scripts.run_extraction --pdf research/medical_record/datasets/development/pdfs/full.pdf --out research/medical_record/experiments/full.json
} finally {
  $env:PYTHONPATH = $oldPath
  $env:MEDICAL_RECORD_AI_PROVIDER = $oldProvider
  $env:MEDICAL_RECORD_AI_MAX_RETRIES = $oldRetries
}
~~~

Đặt retries=0 khi smoke, tối đa ba request cho full, missing và negated. Kiểm JSON theo contract và từng nguồn với ground truth, báo sai khác, phiên bản, số lượt, token và thời gian đã khử nội dung. Không có key hoặc thiếu bằng chứng AI thật thì G1 còn BLOCKED. Không dùng kết quả mock thay phép đo.

FR17 T039. Chỉ với mẫu tổng hợp đã duyệt, dùng thư mục experiments có ACL giới hạn tài khoản nghiên cứu. CLI `run_extraction.py` cần khóa Fernet độc lập `MT1_DIAGNOSTICS_KEY` từ kho bí mật và `MT1_DIAGNOSTICS_EXPIRES_AT` là Unix timestamp theo hạn lưu đã duyệt khi dùng `--diagnostics-out research/medical_record/experiments/run.fernet`. Không dùng API key làm khóa, không lưu khóa trong repo, lệnh hay artifact. Không cấu hình khóa cho Web. Tệp mã hóa giữ cả phản hồi lỗi. Đầu ra nghiệp vụ `--out` vẫn là JSON khi thành công, cần lưu riêng tư và xóa theo hạn lưu.

Replay dùng `--replay-from` với cùng khóa, PDF, cấu hình và đúng một response live đạt schema. Không dùng phản hồi sửa riêng nhóm làm phản hồi toàn hồ sơ. Hết hạn CLI chặn đọc. Người quản lý chạy `run_extraction.py --purge-expired research/medical_record/experiments/run.fernet` với cùng khóa để xóa riêng tệp đã hết hạn. Chưa có lịch xóa nền. JSON chẩn đoán lịch sử chỉ dùng cho benchmark offline cũ. Đo thời gian replay riêng, token thuộc phản hồi live gốc.

Chạy đối chứng từ gốc repo bằng PowerShell với `$env:PYTHONPATH="backend"; $env:PYTHONUTF8=1; backend/.venv/Scripts/python.exe research/medical_record/scripts/replay_production.py --no-write`.

### T041 · Chỉ nghiên cứu offline

T043 dùng lại logic chung trong backend/app/modules/extraction/real_ai/{item_validation,page_recovery,fr17}.py. Với cấu hình Gemini local đã duyệt, đặt `$env:MT1_FR17='1'` trước khi khởi động Backend để dùng extraction_v5_1. Bỏ biến và khởi động lại để dùng v4. Không đổi cấu hình OCR. Pipeline key thay đổi nên thao tác xử lý lại có thể gọi dịch vụ thật. Chỉ chạy khi đã duyệt dữ liệu và ngân sách. Cấu hình mock giữ nguyên. Để test offline từ backend, chạy `.venv/Scripts/python.exe -m pytest tests/test_fr17_web.py -q` với HTTP giả lập. Đối chứng B chỉ tồn tại trong research.

Pilot CTSN dùng `research/medical_record/scripts/fr17_pilot.py`. Từ gốc repo với PYTHONPATH và cấu hình local như trên, chạy `uv run --no-project --python backend/.venv/Scripts/python.exe --env-file .env.local python research/medical_record/scripts/fr17_pilot.py` để kiểm offline. Mặc định không gửi request. Công cụ kiểm allowlist và hash PDF, tính hash input, prompt, schema. Hash prompt pilot v4 bắt đầu c615f326, v5 9a88a0be, v5.1 5cbb7522. Schema v4 cc782d1c, v5 và v5.1 dabf2733. Không tái sử dụng quyền live của pilot đã kết thúc. Chỉ có tổng hợp trong tasks.md, không có raw để replay các lượt này.

Thay `--no-write` bằng `--fr17` để kiểm lại cùng phản hồi v4 theo item. Lệnh không ghi artifact. A dùng validate_item hiện hành và kiểm xung đột assertion, B kiểm schema và nguồn, C thêm quy tắc FR17. Số item giữ gồm cả item có cảnh báo cần đối chiếu. Phép thử này không mô phỏng retry hoặc loại toàn nhóm của production. Các thuộc tính riêng v5 không có trong raw v4.

Trong backend chạy `.venv/Scripts/python.exe -m pytest tests/test_fr17_trial.py -q`. Prompt ứng viên nằm ở `fr17_trial.PROMPT`, schema sinh từ `Response.model_json_schema()`. Dùng `evaluate` trên JSON giả lập để cô lập item, truyền `complete=False` nếu chưa đọc đủ. `retry_delay` và `repair_item` chỉ thử chính sách offline. Không kết nối với provider hoặc Report. Cảnh báo CHECK_DOSE_LINK không chứng minh liều đúng, phải đối chiếu trước khi sử dụng.

## G2 · Backend Completion Gate

Dùng PostgreSQL 17.9 và storage test cô lập theo .github/workflows/foundation.yml. Từ backend sau migration và cấu hình test như 003 chạy

~~~text
uv run --locked alembic upgrade head
uv run --locked alembic current --check-heads
uv run --locked ruff check --no-cache .
uv run --locked ruff format --check .
uv run --locked pytest -q tests/test_real_ai.py tests/test_medical_documents.py tests/test_medical_extraction.py tests/test_medical_extraction_contract.py tests/test_report_sources.py tests/test_report_generation_api.py tests/test_doctor_report_transactions.py
~~~

Kiểm DB mới và Mock cũ, compare OpenAPI, chạy cả provider với SDK giả. Dùng barrier giữ SDK, chứng minh không checkout connection trong thời gian chờ, request khác tiến triển, request trùng không gửi thêm. Thử revoke, khóa tài khoản, ADMIN, session hết hạn, digest đổi, hai ca cùng file, late completion, lỗi commit, config đổi và restart. Kiểm fingerprint và xác nhận 006 trước/sau, log không rò. G1 đạt, G2 đủ bằng chứng, contract chốt và không blocker mới bàn giao.

## G3 · Antigravity

Node 22.17.1, npm 10.9.2 theo PROJECT. Từ frontend chạy npm run test -- src/features/medical-record và npm run test:e2e -- medical-record.spec.ts report-generation.spec.ts consultation.spec.ts trong môi trường Playwright của CI. Dùng Mock và mô phỏng phản hồi Gemini offline, kiểm upload → phân tích → năm nhóm → click trang hai → zoom/resize/rotation/crop, mất quyền, đổi ca, chờ, lỗi, retry, nhãn báo cáo. Nghiệm thu demo Web thật riêng ngoài CI với một PDF tổng hợp đã duyệt và một request không retry, kiểm lại nguồn.

## G4 · Nghiệm thu

Independent Reviewer kiểm chéo. Khi lỗi sửa đúng scope, chạy lại failed và affected. Tại revision cuối chạy Full-stack CI gồm Backend (full pytest PostgreSQL), Frontend (npm run lint, format:check, typecheck, test, build qua npm run từng script) và Playwright E2E đầy đủ. Không bỏ test, không gom PASS khác tree. Ghi git rev-parse HEAD, git rev-parse HEAD^{tree} (quote đối số trong PowerShell), lệnh, môi trường, kết quả, run ID và bằng chứng đã lọc vào tasks.md. Người dùng nghiệm thu SC1–3, SC4 chỉ ghi protocol.
