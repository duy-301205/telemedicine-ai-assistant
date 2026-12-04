# Research — Foundation

## Hiện trạng và tái sử dụng

- **Bằng chứng T001 ngày 2026-12-02** — Trên nhánh `001-foundation` tại `16acc120abdbf858b4877ecb865393f786807424`, `git status --short --branch --untracked-files=all` chỉ hiện tên nhánh. `git ls-tree --name-only HEAD`, `git ls-files` và `Get-ChildItem -Force -Name` xác nhận checkout gồm tài liệu dự án, Spec Kit và đặc tả Foundation.
- **Kiểm kê source, manifest và CI** — Quét tên tệp bằng `rg --files --hidden --no-ignore`, bỏ thư mục metadata Git, cho các mẫu source Python/JavaScript/TypeScript, manifest, lockfile, Docker/Compose và `.github/workflows/`. Kết quả duy nhất là `.specify/scripts/powershell/markdown_sections.py`, công cụ Spec Kit. Checkout chưa có mã ứng dụng, manifest hay lockfile ứng dụng, cấu hình Docker/Compose hoặc workflow GitHub Actions.
- **Quyết định FR-006** — Giữ tài liệu và công cụ Spec Kit hiện có, tạo mới nền tảng ứng dụng trong các task sau. Prototype bên ngoài chưa được cung cấp hoặc xác nhận quyền sử dụng. Chỉ đánh giá tái sử dụng khi được cung cấp hợp lệ, có quyền sử dụng và qua đối chiếu với đặc tả.

## Phiên bản và tái lập

- **Điều chỉnh môi trường nghiệm thu T016 (2026-12-03)** — Người dùng phê duyệt dùng Windows 10 x64 thay Windows 11 x64 để khớp máy phát triển thực tế (Windows 10 Pro 22H2, build 19045.6466, x64). CI giữ Ubuntu 24.04 x64.

| Nhóm | Dòng phiên bản chọn |
| --- | --- |
| Runtime frontend | Node.js 22.17.1, npm 10.9.2 |
| Frontend | React và React DOM 19.2.x, TypeScript 5.9.x, Vite 8.3.x. Chọn plugin React chính thức có peer range gồm Vite 8. |
| Kiểm tra frontend | Vitest 5.x, Playwright 1.x, ESLint 10.x, typescript-eslint 8.x có peer range gồm ESLint 10 và TypeScript 5.9, Prettier 3.x |
| Runtime backend | Python 3.12.x, uv 0.x |
| Backend | FastAPI 0.128.x, Uvicorn 0.40.x, SQLAlchemy 2.0.x, Alembic 1.18.x, psycopg binary 3.3.x |
| Kiểm tra backend | pytest 9.x, Ruff 0.x, HTTPX 0.28.x cho TestClient |
| DB và host | PostgreSQL 17.x trên image Bookworm, Windows 10 x64 với PowerShell 7 và Docker Compose v2, CI Ubuntu 24.04 x64 |

- **Quyết định** — Chọn patch được phát hành trong các dòng trên lúc khởi tạo, ghi phiên bản runtime và công cụ chính xác trong cấu hình repo, khóa dependency với `uv.lock` và `package-lock.json`. Pin cùng tag patch và digest PostgreSQL cho local và CI, pin GitHub Actions theo commit SHA. CI dùng `uv sync --locked`, `npm ci` và Chromium theo Playwright đã khóa.
- **Lý do** — Node.js 22.17.1 thỏa điều kiện runtime của Vite, Vitest, Playwright và ESLint đã khóa. SQLAlchemy 2.0 hỗ trợ dialect psycopg. PostgreSQL 17 còn được hỗ trợ. Psycopg binary tránh biên dịch libpq local. Xác minh peer dependency và wheel trên Windows và Linux khi tạo lockfile. Chưa chạy resolver vì repo chưa có manifest.
- **Phương án đã xét** — Dùng phiên bản trôi nổi theo từng máy và tự biên dịch libpq. Lockfile và binary wheel giảm khác biệt giữa môi trường. Nếu resolver phát hiện xung đột, điều chỉnh trong các dòng đã chọn hoặc báo người dùng khi cần đổi dòng.

Tài liệu đối chiếu: [Vite releases](https://vite.dev/releases), [Vitest migration](https://vitest.dev/guide/migration/), [Playwright](https://playwright.dev/docs/intro), [ESLint](https://eslint.org/docs/latest/use/getting-started), [typescript-eslint](https://typescript-eslint.io/users/dependency-versions/), [uv locking](https://docs.astral.sh/uv/concepts/projects/sync/), [SQLAlchemy pooling](https://docs.sqlalchemy.org/en/20/core/pooling.html), [psycopg](https://www.psycopg.org/install/), [PostgreSQL support](https://www.postgresql.org/support/versioning/).

## Kiến trúc và CI

- **Quyết định** — Một backend module hóa, frontend chạy trên host, PostgreSQL qua Compose ở local và service container trên runner Linux trong CI. Sử dụng quyền `contents: read`, dữ liệu phi y tế và thông tin kết nối chỉ dành cho lượt chạy. Thông tin đăng nhập thật và tệp `.env` không đưa vào Git hoặc artifact.
- **Lý do** — Cấu hình tương đương về phiên bản DB, dùng cổng cố định ở loopback local và DB ngắn hạn trong CI. Cần quyền chạy Actions và mở draft PR để thu SC-003. Dùng `pull_request` cho kiểm tra trước merge, với draft PR cùng repository để tránh giới hạn của fork.
- **Phương án đã xét** — Chia thành microservices hoặc container hóa frontend/backend local. Chứng minh kết nối và ranh giới module chỉ cần một backend và một DB. Rủi ro chính là Docker chưa chạy, cổng bận, runner thiếu browser dependency hoặc quyền Actions. Dùng kiểm tra khởi động, cổng cố định fail-fast, dependency cài bằng Playwright và xác nhận quyền trước khi thu bằng chứng.

Tài liệu đối chiếu: [GitHub Actions PostgreSQL service containers](https://docs.github.com/en/actions/tutorials/use-containerized-services/create-postgresql-service-containers).
