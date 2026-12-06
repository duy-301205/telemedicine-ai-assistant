# Synthetic X-ray Fixtures (Feature 004)

Mọi ảnh trong thư mục này là **ảnh tổng hợp (synthetic)** được vẽ hoàn toàn bằng Pillow (`generate_fixtures.py`), không sử dụng dữ liệu bệnh nhân thật hay ảnh từ bộ dữ liệu hạn chế quyền (như VinDr-CXR).

## Danh sách fixture

- `synthetic_cxr_primary.png` (`512×640`, grayscale PNG, Orientation=1): khớp `synthetic_cxr_primary.json` qua `source_sha256`, có đủ 3 nhãn (`Cardiomegaly`, `Pleural Effusion`, `Lung Opacity`), 2 ROI hợp lệ và 1 nhãn có danh sách ROI rỗng.
- `synthetic_cxr_rotated_exif.jpg` (raw `640×480` JPEG, EXIF Orientation=6 → chuẩn hóa thành `480×640` PNG): khớp `synthetic_cxr_rotated_exif.json` qua `source_sha256` của byte nguồn JPEG, có ROI `Lung Opacity` theo hệ trục đã chuẩn hóa (`480×640`).
- `synthetic_cxr_unmatched.png` (`256×256` PNG): không nằm trong `manifest.json`, dùng để kiểm tra nhánh `no_fixture`.
- `manifest.json`: ánh xạ `source_sha256` → JSON fixture hợp lệ. Không chứa fixture lỗi.

## Tái tạo

Từ thư mục `backend/`:

```bash
uv run --locked python app/modules/xray/fixtures/generate_fixtures.py
```
