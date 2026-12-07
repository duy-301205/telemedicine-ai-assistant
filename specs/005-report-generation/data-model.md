# Data Model: Report Generation

## Tables

### report_versions

| Trường | Dạng | Ràng buộc |
| --- | --- | --- |
| id, case_id | UUID | id PK, case_id FK ca. Unique (case_id, id) cho FK composite |
| version | Integer | Số tăng dần theo lần insert của ca, > 0, unique (case_id, version). Bản dùng lại giữ số cũ |
| generator_id, generator_version | Text | Không rỗng, ổn định theo phiên bản bộ tạo |
| source_fingerprint | Text | SHA-256 hex, unique (case_id, source_fingerprint, generator_id, generator_version) |
| schema_version | Integer | Phiên bản cấu trúc snapshot/content, > 0 |
| source_snapshot, content | JSONB | DTO validated, giữ nguyên sau công bố. Snapshot gồm hai nguồn và provenance, content gồm nhận định, evidence ID, mục thiếu và checklist |
| created_by, created_at | UUID, timestamptz | Actor theo quy ước 002 và giờ UTC. Giữ nguyên khi dùng lại |

Chỉ insert vào versions từ use case 005. 005 không có thao tác update/delete. Giữ quan hệ ca và actor theo chính sách hiện hành. Các ID tài liệu, extraction marker, ảnh, attempt và ROI trong snapshot là giá trị lịch sử, không tạo FK có thể xóa lịch sử hoặc cản thay ảnh.

### report_current

| Trường | Dạng | Ràng buộc |
| --- | --- | --- |
| case_id | UUID | PK và FK ca |
| report_id | UUID | Composite FK (case_id, report_id) → report_versions(case_id, id) |

Ca chưa tạo thiếu pointer. Báo cáo mới hay chọn lại lịch sử chỉ ghi pointer trong giao dịch công bố. History sắp xếp version giảm dần và phân trang theo version. Pointer có thể trỏ bản có version thấp hơn khi dùng lại đầu vào lịch sử.

### Audit

Mở rộng audit hiện hữu với `REPORT_GENERATE`, `REPORT_REGENERATE`, `REPORT_EXPORT`, `REPORT_ACCESS_DENIED`. Lưu actor, action, outcome, UTC, case_id/report_version_id khi xác định và phù hợp quyền, reason_code theo allowlist nếu cần. Định danh audit tách khỏi lifecycle report, không log fingerprint, nội dung hoặc token. Ghi migration/model/service/contract audit tương ứng. Tái dùng 90 ngày retention. Migration thử upgrade, downgrade trên DB trống và downgrade từ chối khi còn bản hoặc event 005 có thể mất.

| Trường audit_logs | Ràng buộc cho sự kiện báo cáo |
| --- | --- |
| actor_user_id | UUID theo quy ước 002, có thể null nếu chưa xác định |
| action | Một trong bốn action REPORT ở trên |
| outcome | SUCCESS, FAILURE hoặc DENIED |
| occurred_at | Timestamp UTC |
| case_id, report_version_id | UUID tùy chọn, chỉ ghi khi xác định và phù hợp quyền, không phụ thuộc vòng đời báo cáo |
| reason_code | Tùy chọn, theo allowlist audit |

## Snapshot và fingerprint

- Mỗi nhánh có trạng thái `missing`, `not_processed`, `in_progress`, `no_fixture`, `failed` hoặc `valid`. In-progress chỉ khi nguồn có trạng thái thật. Thiếu trường trong valid được biểu diễn riêng bằng mục thiếu. Giữ metadata nhận diện ca tối thiểu.
- PDF gồm document ID và digest, extraction source/update marker, dữ kiện của năm nhóm, vị trí trang/vùng và trích dẫn theo schema 003. Provider version có thể null. X-quang gồm image ID và digest, attempt ID, trạng thái, mốc nguồn, provider id/version, ba score và ROI theo 004 khi có. Ảnh chưa phân tích vẫn giữ đúng identity. Các ID và timestamp phục vụ truy vết, cùng dữ kiện đủ để tái hiện bản đã công bố.
- Encode canonical theo schema version, Unicode NFC, key có thứ tự, timestamp UTC quy ước, số hữu hạn và thứ tự mảng ngữ nghĩa ổn định. Hash của projection bao gồm identity, lifecycle, provenance và nội dung công bố. Loại request/response metadata và availability động. Source token là hash của projection hiện tại cộng định danh/phiên bản bộ tạo theo encoding xác định. Không gửi chi tiết digest lưu trữ hoặc đường dẫn nội bộ ra API.
- `stale` so fingerprint nguồn hiện tại với snapshot. `generatorChanged` so riêng bộ tạo hiện hành. Availability được tính khi đọc/xuất theo quyền hiện tại và đúng định danh nguồn. Snapshot cũ vẫn giữ ảnh/attempt cũ; ảnh đã thay không còn link. Nếu nguồn còn được phép nhưng đã mất bytes, ghi unavailable. Nếu nguồn mất quyền độc lập với ca, bỏ cả dữ liệu phụ thuộc nguồn khỏi projection và từ chối export khi không thể biểu diễn trung thực bản đã chọn.

## Protocol công bố

1. Xác minh CSRF, phiên và ca. Dưới khóa identity → ca, kiểm DOCTOR, đọc source snapshot, quy tắc đang chạy và pointer. Source token sai trả `REPORT_SOURCE_CHANGED`. Nếu target đã là bản hiện hành thì tái dùng bản đó kể cả khi expectedCurrentReportId là pointer cũ. Với target khác, kiểm expected current, sau đó kiểm ít nhất một nguồn valid. Tạo DTO bên ngoài giao dịch nếu cần.
2. Lấy lại khóa theo cùng thứ tự, xác minh session, membership và DOCTOR. Đọc lại snapshot/tokens cùng pointer. Mất quyền từ chối. Nguồn/bộ tạo đổi trả 409 trước reuse. Nếu bản đích đang hiện hành trả 200. Nếu pointer khác precondition và khác target trả `REPORT_CURRENT_CHANGED`. Nếu hợp lệ, chọn version cũ hoặc insert một bản mới.
3. Ghi pointer, success audit và commit. Trả 201 cho insert hoặc 200 cho reuse. Unique constraint bảo vệ cả khi có regression trong application locking. Nếu gặp unique race, rollback và kiểm lại trong giao dịch mới qua cùng quy tắc, tránh tiếp tục trên transaction lỗi. Rollback không tạo bản hoặc pointer nửa chừng; ghi failure audit an toàn sau rollback khi phù hợp.
4. Nếu mất ACK commit, không kết luận rollback hoặc tự phát lại một mutation có precondition mới. Trả lỗi sẵn có nếu còn có thể trả phản hồi. Client đọc lại workspace để nhận diện trạng thái hiện tại. Nếu chủ động thử lại request cũ với cùng source token/expected ID, áp dụng đúng protocol ở trên. Đã commit và target còn hiện hành trả 200 cùng ID; chưa commit và dữ liệu vẫn khớp thì có thể tạo; quyền, nguồn hoặc pointer thay đổi thì guard/409 tương ứng.
5. Readiness/read có projection nhất quán với committed state. Export kiểm quyền trước đọc snapshot và sau render, trước phát hành attachment. Nếu projection export đã khác, trả `REPORT_EXPORT_CHANGED`. GET export không thay đổi report, chỉ ghi access audit. Không thể thu hồi bytes đã gửi theo D4.
