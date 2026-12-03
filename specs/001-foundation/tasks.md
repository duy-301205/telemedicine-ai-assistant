# Tasks — 001 Foundation

**Nguồn** — [Spec](spec.md), [Plan](plan.md), [OpenAPI](contracts/readiness.openapi.yaml), [Data model](data-model.md), [Research](research.md), [Quickstart](quickstart.md).

## Format và phạm vi file

Mỗi mục dùng checkbox, ID, nhãn [P] nếu chạy song song, nhãn story trong pha US và nhãn nhóm. Đường dẫn trong task tính từ gốc repo. Phạm vi liệt kê là giới hạn chỉnh sửa, còn task rà soát chỉ đọc. Xem kết quả Analyze và quyết định phê duyệt trong [Spec](spec.md#rà-soát-và-phê-duyệt). Chỉ triển khai task đã được giao, ở trạng thái Ready và đủ dependency.

Codex giữ `backend/`, cấu hình root và `.github/workflows/`. Antigravity giữ `frontend/`. Codex điều phối OpenAPI tại T002, Antigravity xác nhận cách dùng. Thay đổi contract sau checkpoint phải được hai bên thống nhất trước khi cập nhật. Codex cập nhật trạng thái trong `tasks.md` khi nhận bàn giao.

## Phase 1 — Setup

- [X] T001 [SHARED] Codex — Rà soát checkout và ghi quyết định tái sử dụng tại `specs/001-foundation/research.md`. **Phụ thuộc** — Duyệt spec/plan và giao task Ready. **Nghiệm thu** — Có bằng chứng kiểm kê. Chỉ xét prototype đã được cung cấp và cho phép. **Kiểm thử** — Đối chiếu Git, manifests, workflow và quyết định FR-006.

## Phase 2 — Foundational

- [X] T002 [SHARED] Codex, Antigravity xác nhận — Chốt `specs/001-foundation/contracts/readiness.openapi.yaml` và giao diện lệnh tại `specs/001-foundation/quickstart.md`. **Phụ thuộc** — T001. **Nghiệm thu** — Hai agent xác nhận route, mã HTTP, body, cache header, proxy, biến và lệnh chạy dùng cho CI. Codex là người ghi file. **Kiểm thử** — Parse YAML và rà hai ví dụ 200/503 cùng kịch bản UI mất dịch vụ.
  - **Bằng chứng T002** — Ngày 2026-12-02, Antigravity ACCEPTED commit `65c60c54e7756c8b1773cbb29d681de42bf8a648` theo xác nhận của người dùng, không có yêu cầu sửa hoặc blocker frontend. Codex đã parse YAML, đối chiếu hai ví dụ 200/503 với schema và xác nhận header bắt buộc. Review thiết kế bao gồm route, body, proxy Vite local/E2E, biến và lệnh CI trong Quickstart, cùng cách phân biệt HTTP 503 hợp lệ với lỗi truy cập. Runtime được kiểm thử ở các task tích hợp.
- [X] T003 [SHARED] Codex — Chuẩn bị `compose.yaml`, `.env.example`, `.gitignore`. **Phụ thuộc** — T002. **Nghiệm thu** — DB chạy loopback, healthcheck hoạt động, phiên bản image được pin để CI tái dùng, cấu hình mẫu dùng giá trị giả, file môi trường thật được bỏ qua. **Kiểm thử** — Kiểm tra cấu hình Compose bằng dữ liệu giả, khởi động DB cô lập và xác nhận Git bỏ qua `.env`.
  - **Bằng chứng T003** — Docker Desktop chạy daemon Linux 27.5.1 với Compose v2.32.4-desktop.1. `docker compose --env-file .env.example config --quiet` đạt và `git check-ignore` xác nhận các tệp `.env` được bỏ qua, còn `.env.example` có thể commit. Đã đối chiếu digest của `postgres:17.9-bookworm` với manifest chính thức để CI tái dùng.
  - **Kiểm thử DB thật ban đầu** — Cổng host 5432 đang có tiến trình lắng nghe. Kiểm thử dùng override tạm cho cổng loopback 15432 trong project riêng `foundation-t003-fe980dac`. `docker compose up -d --wait` đạt, kết nối TCP từ host thành công, DB báo healthy, PostgreSQL 17.9 trả `SELECT 1 = 1` và volume `foundation-t003-fe980dac_postgres_data` gắn đúng thư mục dữ liệu. Đã dừng container thử với mã thoát 0 và giữ volume.
  - **Kiểm thử bổ sung ngày 2026-12-02** — Compose mặc định ánh xạ `127.0.0.1:15432` đến cổng container `5432`. Với `.env.example`, `docker compose config --quiet` và `docker compose up -d --wait` đạt trong project riêng `foundation-t003-port-044db052`, không dùng override. DB báo healthy, TCP từ host kết nối được qua 15432 và PostgreSQL 17.9 trả `SELECT 1 = 1`. Đã dừng riêng container thử, giữ volume. PID lắng nghe trên cổng 5432 vẫn là 5780 trước và sau kiểm thử.

**Checkpoint trước khi tách việc** — T001–T003 hoàn tất và hai agent dùng cùng bản OpenAPI, quy ước môi trường và tên lệnh.

## Phase 3 — US1 · Chạy và kiểm tra kết nối (P1)

**Kiểm thử độc lập** — Từ checkout sạch, chạy quickstart trên Windows và quan sát một lượt 200 qua trình duyệt. Chạy riêng năm tình huống SC-002 trên stack thử.

- [X] T004 [P] [US1] [BE] Codex — Tạo baseline Python/uv và Ruff tại `backend/pyproject.toml`, `backend/uv.lock`, `backend/.python-version`. **Phụ thuộc** — T003. **Nghiệm thu** — Khóa runtime và dependency đã chọn cho backend, pytest và lint/format. **Kiểm thử** — `uv lock --check`, `uv sync --locked` trên Windows và xác minh lại trên Linux tại T013/T014.
  - **Bằng chứng** — Windows x64, Python 3.12.16, uv 0.13.6. uv lock --check và uv sync --locked đạt, Ruff 0.17.6 khởi chạy. Linux chờ T013/T014.
- [X] T005 [P] [US1] [FE] Antigravity — Tạo baseline trong `frontend/` (manifest, lockfile, runtime, config Vite/TS/Vitest/Playwright/ESLint/Prettier, entrypoint). **Phụ thuộc** — T003. **Nghiệm thu** — Có script theo quickstart, proxy /api ở local/E2E và dependency đã khóa. **Kiểm thử** — `npm ci`, lint, format check, typecheck và build trên Windows, xác minh lại trên Linux tại T013/T014.
  - **Bằng chứng** — Antigravity review GO, commit `e049a470d3fc1c503ccd2ef4f90ae1b6beaa310f` có trong HEAD. Đối chiếu bằng `npm ci`, lint, format, typecheck và build trên checkout thử Windows. Node 22.17.1/npm 10.9.2 đã chạy. Node 24/npm 11 theo Plan chưa được kiểm thử. Format đạt khi checkout giữ LF, cấu hình Git tự chuyển CRLF gây Prettier báo khác dòng.
- [X] T006 [P] [US1] [BE] Codex — Viết pytest trong `backend/tests/` cho cấu hình, OpenAPI/runtime và DB. **Phụ thuộc** — T004. **Nghiệm thu** — Test có assertion cho 200/503, header/body, truy vấn thật, lỗi khi thực thi sau kết nối và không lộ bí mật. DB tích hợp nhận `TEST_DATABASE_URL`. **Kiểm thử** — Rà test và fixture theo contract, kiểm tra cú pháp tệp test. Hoàn tất khi đã soạn đủ test. Kết quả chạy pytest được ghi ở T010/T012.
  - **Bằng chứng** — Đã soạn pytest cho cấu hình, OpenAPI, 200/503, truy vấn PostgreSQL thật và test double sau kết nối. Ruff và compileall trên tests đạt. Chạy bộ pytest sau khi nối API tại T010.
- [X] T007 [P] [US1] [FE] Antigravity — Viết Vitest và fixture bám OpenAPI tại `frontend/src/features/readiness/` (chỉ tệp test/fixture). **Phụ thuộc** — T005. **Nghiệm thu** — Bao phủ 200, 503, phản hồi sai, lỗi mạng, timeout và lần kiểm tra lại. **Kiểm thử** — Rà test và fixture theo contract. Hoàn tất khi đã soạn đủ test. Kết quả chạy Vitest với mock được ghi ở T009.
  - **Bằng chứng** — Commit `887e85fc0c0dc41a23bc1c27ab0a1af7abeb58cf` có trong HEAD. Đã đối chiếu fixture và kịch bản 200/503, payload sai, lỗi mạng, timeout và kiểm tra lại. Regression Vitest 14/14 PASS với mock.
- [X] T008 [P] [US1] [BE] Codex — Tạo cấu hình, SQLAlchemy probe và Alembic trong `backend/app/core/`, `backend/app/db/`, `backend/migrations/`, `backend/alembic.ini`. **Phụ thuộc** — T006. **Nghiệm thu** — Áp dụng [data-model.md](data-model.md) cho `Cấu hình DB.DATABASE_URL`, có giới hạn kết nối/truy vấn theo plan và migration bootstrap trên DB trống. **Kiểm thử** — Cấu hình thiếu/sai, redact canary, `alembic upgrade head` và truy vấn trên DB thử thật.
  - **Bằng chứng** — PostgreSQL 17.9 thử cô lập tại 127.0.0.1:15432. Xác nhận DB trống, connect_timeout=2s và statement_timeout=1s, alembic upgrade head và current 0001_foundation (head) đạt. 7 pytest cấu hình/canary/probe thật đạt, Ruff đạt. Sắp xếp lại import test khi app xuất hiện.
- [X] T009 [P] [US1] [FE] Antigravity — Dựng client và UI trong `frontend/src/features/readiness/` và nối entrypoint `frontend/src/App.tsx`. **Phụ thuộc** — T007. **Nghiệm thu** — Áp dụng [data-model.md](data-model.md) cho `Trạng thái kiểm tra trên UI.trạng thái`; hiển thị đúng từng kết quả, không giữ báo sẵn sàng cũ. **Kiểm thử** — Chạy `npm run test` cho bộ Vitest T007 và ghi kết quả. Chạy build, kiểm tra timeout và màn hình khi proxy lỗi.
  - **Bằng chứng** — Commit `e03a930dad80059305a4aa2e85045a3d7340c86b` có trong HEAD. Vitest 14/14 PASS, build đạt. Nợ kỹ thuật frontend: dọn AbortController khi component unmount.
- [X] T010 [P] [US1] [BE] Codex — Nối readiness trong `backend/app/main.py` và `backend/app/modules/readiness/`. **Phụ thuộc** — T008. **Nghiệm thu** — Áp dụng [data-model.md](data-model.md) cho `Kết quả readiness.status` và `Kết quả readiness.code` theo OpenAPI, có header chống cache và lỗi đã làm sạch. **Kiểm thử** — Chạy Ruff và bộ pytest T006 với DB thử thật và test double có ghi nhãn. Ghi kết quả, đối chiếu OpenAPI sinh từ FastAPI và kiểm tra `Cache-Control: no-store` trên cả hai phản hồi 200/503 từ FastAPI.
  - **Bằng chứng** — uv run --locked ruff check . và ruff format --check . đạt. Pytest 12/12 với PostgreSQL 17.9 thật tại 127.0.0.1:15432, gồm một test double lỗi thực thi sau kết nối. OpenAPI sinh từ FastAPI khớp toàn bộ YAML đã duyệt. Uvicorn thật trả 200 → 503 → 200 khi dừng và khởi động lại DB thử, cả hai mã có đúng JSON và Cache-Control: no-store. Đã dừng riêng DB thử sau nghiệm thu. Pytest ghi một cảnh báo deprecation từ Starlette/AnyIO.
  - **Remediation sau review `e1ec13b`** — Ruff lint không cache và format đạt. Pytest 20 PASS, 0 FAIL, 0 SKIP trên Windows với PostgreSQL 17.9 thật. Alembic lên `0001_foundation` và Uvicorn xác nhận 200 → 503 → 200 với payload và cache header theo contract. Startup từ chối tùy chọn URL sai trước khi kết nối. Foundation hỗ trợ query options `sslmode` và `application_name`. Test subprocess xác nhận stdout/stderr của Alembic và Uvicorn không chứa URL hay canary giả trong các ca lỗi đã thử. Pytest đọc trực tiếp YAML được duyệt.
  - **Nợ kỹ thuật** — Starlette 0.52.1 dùng alias `anyio.abc.BlockingPortal` đã deprecated với AnyIO 4.16.0. Bản sửa upstream có ở Starlette 1.7.0, ngoài dải `<1.0.0` của FastAPI 0.128.8. Giữ phiên bản runtime hiện tại và cảnh báo pytest. [Starlette #3498](https://github.com/Kludex/starlette/pull/3498).
- [X] T011 [P] [US1] [QA] Antigravity — Viết Playwright trong `frontend/e2e/` cho kết nối thật và lỗi dịch vụ. **Phụ thuộc** — T009. **Nghiệm thu** — Kịch bản kiểm tra 200 qua proxy thật và có cách tái hiện lỗi backend. **Kiểm thử** — Chạy `npx playwright test --list` trong `frontend/` và ghi kết quả phát hiện test để hoàn tất việc soạn kịch bản. T012 chạy Playwright trên stack thật.
  - **Bằng chứng** — Commit `ea996ac` có trong HEAD. Playwright discovery phát hiện 3 test. Kết quả chạy browser nằm ở T012.
- [X] T012 [US1] [QA] Codex điều phối, Antigravity chạy browser — Checkpoint tích hợp. Chỉ đọc `backend/`, `frontend/`, `compose.yaml`; Codex ghi bằng chứng vào `specs/001-foundation/tasks.md`. **Phụ thuộc** — T010, T011. **Nghiệm thu** — Đạt SC-001 và 5/5 tình huống SC-002, gồm cả hai biến thể cấu hình, có 0 bí mật trong đầu ra kiểm tra. **Kiểm thử** — Chạy quickstart và Playwright T011 trên stack thật từ checkout sạch, ghi kết quả. Dừng/chạy lại DB thử để chứng minh 503 → 200 và xác minh `Cache-Control: no-store` trên cả hai phản hồi qua proxy. Dừng backend để kiểm tra lỗi truy cập. Chạy hoặc đối chiếu kết quả pytest T006 cho cấu hình thiếu/sai và lỗi truy vấn. Ghi riêng bằng chứng mock và thật.
  - **Bằng chứng** — Checkout sạch từ `4c7e53f`, Windows Node 22.17.1/npm 10.9.2. SC-001 đạt với Chromium → Vite 5173 → FastAPI 8000 → PostgreSQL 17.9 tại 15432 (`SELECT 1 = 1`, Alembic upgrade đạt). SC-002 local đạt 5/5: thiếu và sai cấu hình đều bị từ chối trong pytest, dừng FastAPI thật làm proxy trả 502 và UI báo lỗi truy cập, dừng DB trả 503, test double lỗi truy vấn sau kết nối thật trả 503, khởi động lại DB trả 200. Cùng trang kiểm tra lại hiển thị đúng lần mới và không giữ trạng thái sẵn sàng cũ. 200/503 qua proxy có đúng JSON và `Cache-Control: no-store`. Pytest 20 PASS, Vitest 14 PASS, Playwright 3 PASS (2 ca thật, 1 ca proxy lỗi giả lập), cả ba bộ 0 FAIL/0 SKIP. Canary giả có 0 lượt xuất hiện trong log, response, UI/console và artifact Playwright đã rà. Đã dừng riêng stack kiểm thử và giữ volume. Linux/CI chưa nghiệm thu.

## Phase 4 — US2 · Kiểm tra thay đổi tự động (P2)

**Kiểm thử độc lập** — Từ cùng cấu hình chuẩn, chạy bộ quality gate và quan sát một lượt CI xanh, một lượt đỏ ở đúng bước kiểm thử.

- [X] T013 [US2] [CI] Codex — Cấu hình `.github/workflows/foundation.yml`. **Phụ thuộc** — T004, T005, T010, T011. **Nghiệm thu** — Workflow PR với runner Linux, DB thử pin như local, quyền tối thiểu, cài locked và chạy đủ quality checks trong plan, kể cả Playwright thật. Test lỗi làm job thất bại. **Kiểm thử** — Rà cấu hình workflow, chạy lệnh tương ứng local. Xác nhận runner và service thật ở T014 sau khi được cấp quyền.
  - **Bằng chứng T013** — Workflow PR gồm một job Ubuntu 24.04 với PostgreSQL service cùng digest local, quyền contents: read, Actions pin SHA và lockfile cho cả hai stack. Windows local: clone thường với autocrlf=true giữ LF theo commit 8322723 và Prettier đạt. Python 3.12.16/uv 0.13.6, Node 24.23.0/npm 11.6.2, actionlint và Bash syntax đạt. Ruff, Alembic, 20 pytest trên DB thật, lint/format/typecheck/build frontend, 14 Vitest và 3 Playwright Chromium đều đạt. Kiểm tra local xác nhận gate pytest truyền mã lỗi và chặn output chứa canary. Không upload artifact. Runner, PostgreSQL service và bằng chứng CI xanh/đỏ chờ T014.
- [X] T014 [US2] [QA] Codex — Thu bằng chứng CI tại `specs/001-foundation/tasks.md`. **Phụ thuộc** — T012, T013, remote GitHub, Actions bật, runner khả dụng và quyền được cấp để push nhánh, mở/đóng draft PR, đọc log và truy cập artifact CI đã tạo. **Phạm vi thử tạm** — Chỉ một assertion trong test thuộc `backend/tests/` trên nhánh tạm cùng repo. **Nghiệm thu** — SC-003 có URL và SHA của một lượt thành công và một lượt thất bại ở assertion dự kiến, kèm tên bước và kết quả rà canary cho SC-002. **Kiểm thử** — Dùng cùng workflow và canary giả, không dùng secret thật. Rà log và tất cả artifact được tạo của cả hai lượt để xác nhận giá trị canary không xuất hiện. Chỉ ghi kết quả rà soát, không in hoặc chép giá trị canary vào báo cáo. Đóng draft PR sau khi thu bằng chứng, không merge hay thay đổi nhánh chính. Thiếu quyền GitHub thì ghi BLOCKED, giữ SC-003 và phần bằng chứng CI của SC-002 chưa xác nhận.
  - **CI xanh** — [Run 46920810779](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/46920810779), SHA `3648806cc359fe82a7926a888b713013d73088a3`, [draft PR #4](https://github.com/duy-301205/telemedicine-ai-assistant/pull/4). Runner Ubuntu 24.04, Python 3.12.16, Node 24.22.3, npm 11.6.2, PostgreSQL 17.9 healthy. Cài locked, Ruff lint/format, Alembic, 20 pytest, npm ci, ESLint, Prettier, typecheck, 14 Vitest, build, cài Chromium và 3 Playwright đều đạt.
  - **CI đỏ có kiểm soát** — [Run 46923244110](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/46923244110), SHA `db7af79219c067ed545879dc5d674172e3fb19a9`, [draft PR #6](https://github.com/duy-301205/telemedicine-ai-assistant/pull/6). Cùng workflow. Runner, PostgreSQL service, cài backend locked, Ruff và Alembic đạt. Bước `Pytest with PostgreSQL` thất bại đúng tại assertion đảo trong `test_generated_openapi_matches_contract` với 1 FAIL và 19 PASS. Các bước cài frontend, các gate frontend, cài Chromium và Playwright được bỏ qua sau lỗi.
  - **Rà canary và dọn nhánh** — Quét archive log GitHub của lượt xanh và lượt đỏ trên, có 0 lần xuất hiện canary dạng rõ và 0 artifact cho mỗi run. Hai lượt chẩn đoán với assertion trên fixture DB bị guard chặn output trước khi in, cũng có 0 canary dạng rõ và 0 artifact. Đã đóng draft PR #4, #5, #6 và xóa các nhánh thử. SHA remote của `main` và `codex/update` không đổi trong quá trình chạy. SC-003 và phần bằng chứng CI của SC-002 đạt.

## Phase 5 — US3 · Xác định nơi mở rộng (P3)

**Kiểm thử độc lập** — Reviewer dùng tài liệu hiện có để tìm ba ranh giới module, một contract và quyết định tái sử dụng.

- [X] T015 [US3] [SHARED] Codex — Đối chiếu và cập nhật `specs/001-foundation/quickstart.md` khi cần để chỉ đường tới module và contract thực tế. **Phụ thuộc** — T012. **Nghiệm thu** — Tài liệu hiện có chỉ đúng nơi mở rộng và chạy kiểm tra, dẫn quyết định T001. **Kiểm thử** — Kiểm tra liên kết và đối chiếu với checkout đã tích hợp.
  - **Bằng chứng mới** — Quickstart dẫn 3 ranh giới UI/dịch vụ/DB thực tế, 1 OpenAPI và quyết định T001. Đã kiểm tra 11 liên kết tương đối gồm anchor quyết định, đối chiếu module với checkout và chỉ rõ lệnh smoke/browser. FR-005–006 có tài liệu bàn giao.
  - **Clean checkout** — Clone SHA `07c5fcd` trên Windows 10 Pro build 19045, Node 24.23.0/npm 11.6.2, Python 3.12.16. npm ci, uv sync --locked, Compose, Alembic head và smoke Chromium 1/1 đạt. Browser qua Vite đến FastAPI/PostgreSQL 17.9, HTTP 200 đúng payload và cache header, SELECT 1 trả 1. Git bỏ qua .env, canary giả có 0 lượt xuất hiện trong output đã rà và log FastAPI. Đã dừng stack và xóa container thử.
  - **Đối chiếu FR/SC** — FR-001 và FR-003/SC-001 đối chiếu bằng smoke mới và T012. FR-002/SC-002 dùng lại T012 và rà canary CI T014. FR-004/SC-003 dùng lại CI xanh 46920810779 và đỏ 46923244110 tại T014. SC-004 chờ reviewer độc lập ở T016. Chưa tái kiểm tra Windows 11 riêng. Nợ kỹ thuật AbortController cleanup và cảnh báo Starlette/AnyIO chưa xử lý.
- [X] T016 [US3] [QA] Codex điều phối reviewer độc lập — Rà SC-004, chỉ đọc `frontend/`, `backend/` và `specs/001-foundation/`; Codex ghi kết quả trong `specs/001-foundation/tasks.md`. **Phụ thuộc** — T015 và reviewer được phân công. **Nghiệm thu** — Xác nhận 3/3 ranh giới, 1/1 OpenAPI và 1 quyết định tái sử dụng hoặc tạo mới. **Kiểm thử** — Reviewer truy từ hướng dẫn tới từng đường dẫn và đối chiếu ranh giới thực tế.
  - **Independent Review — GO** — Ngày 2026-12-03, reviewer xác nhận FR-001–FR-006 đạt 6/6 và SC-001–SC-004 đạt 4/4 trên baseline remediation `b40001490ac407637032dcd4bffbd7a6fcfc0464`. SC-004 truy được 3/3 ranh giới giao diện, dịch vụ và truy cập dữ liệu từ [Quickstart](quickstart.md#điểm-mở-rộng), 1/1 [OpenAPI](contracts/readiness.openapi.yaml) và quyết định tạo mới tại T001.
  - **Hai phát hiện MEDIUM đã xử lý** — Frontend `1b31de93975a9422233ddae5bc0e4d14e76fb6ea` áp dụng deadline cho cả request và response body. Regression đạt với headers đến muộn, body đến muộn, body treo và phản hồi đúng hạn. Người dùng phê duyệt Windows 10 x64 và smoke từ clone sạch trên Windows 10 Pro 22H2 build 19045.6466 xác nhận SC-001.
  - **PR #10** — Reviewer xác minh PR đã merge vào `main` tại `d861b11adcd03609ad3bc96e6adfb3154b488eba`, cũng là `origin/main` lúc review. Diff PR chỉ gồm `plan.md`, `research.md`, `quickstart.md` và `spec.md` của Foundation. Cây Git khớp baseline. Không có assertion cố tình sai hoặc thay đổi ngoài phạm vi trong `main`. [PR #10](https://github.com/duy-301205/telemedicine-ai-assistant/pull/10)

## Phase 6 — Hoàn tất nghiệm thu

- [X] T017 [QA] Codex tổng hợp bàn giao — Cập nhật `specs/001-foundation/tasks.md`. **Phụ thuộc** — T012, T014, T016. **Nghiệm thu** — FR-001–006 và SC-001–004 có bằng chứng, nêu file/commit, lệnh, kết quả, blocker và dependency còn lại. **Kiểm thử** — Rà ma trận dưới đây và đối chiếu diff, API, test và CI. Chỉ đánh dấu hoàn tất khi đủ bằng chứng.
  - **Kết quả bàn giao** — Foundation 001 hoàn thành và đủ điều kiện nghiệm thu. Đã đối chiếu 17/17 task theo thứ tự phụ thuộc, đặc tả, plan, API, diff và bằng chứng kiểm thử. T012, T014 và T016 đủ bằng chứng. Không còn blocker kỹ thuật. Commit bàn giao chỉ cập nhật tài liệu và sẵn sàng để người dùng duyệt tích hợp.
  - **Môi trường đã xác minh** — Clean checkout `b40001490ac407637032dcd4bffbd7a6fcfc0464` trên Windows 10 Pro 22H2 x64 build 19045.6466, Node 24.23.0, npm 11.6.2, Python 3.12.16, uv 0.13.6 và PostgreSQL 17.9. CI Ubuntu 24.04 x64 dùng Node 24.22.3, npm 11.6.2, Python 3.12.16, uv 0.13.6 và PostgreSQL 17.9. Windows 11 chưa được kiểm thử.
  - **Lệnh và kết quả tái sử dụng** — `docker compose up -d --wait db`, `uv lock --check`, `uv sync --locked`, `uv run --locked --env-file ../.env alembic upgrade head`, `uv run --locked pytest` với `TEST_DATABASE_URL` của DB thử và `npm ci` đạt. Ruff lint/format, `npm run lint`, `npm run format:check`, `npm run typecheck` và `npm run build` đạt. `npm run test` và hai lượt `npm run test:e2e` theo [Quickstart](quickstart.md) đạt. Mỗi môi trường ghi nhận 20 pytest, 17 Vitest, 3 Playwright PASS, 0 FAIL, 0 SKIP. Playwright gồm smoke stack thật, backend dừng thật và lỗi proxy giả lập. Bàn giao dùng lại các lượt đã xác minh.
  - **CI xanh** — [Run 46936509038](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/46936509038) đạt toàn bộ gate. Head SHA `46a965cc05cd66d327816c9ab7f20f7640f67cf4` và SHA thực sự checkout `d861b11adcd03609ad3bc96e6adfb3154b488eba` cùng cây Git `cd11bcdeeecec8c2d2abc8f5d2cc305babf92f32` với baseline. Archive log có 0 lần xuất hiện canary dạng rõ và lượt chạy có 0 artifact.
  - **CI đỏ** — Tái sử dụng [run T014 46923244110](https://github.com/duy-301205/telemedicine-ai-assistant/actions/runs/46923244110) tại `db7af79219c067ed545879dc5d674172e3fb19a9` vì workflow và quality gate giữ nguyên. Assertion đảo trong `test_generated_openapi_matches_contract` làm bước `Pytest with PostgreSQL` thất bại đúng dự kiến (1 FAIL, 19 PASS). Các bước frontend sau đó bị bỏ qua. Archive log có 0 lần xuất hiện canary dạng rõ và lượt chạy có 0 artifact.
  - **Technical debt chấp nhận trì hoãn** — Dọn `AbortController` khi component unmount và xử lý cảnh báo deprecation Starlette/AnyIO. Nghiệm thu này áp dụng cho nền tảng kỹ thuật và luồng readiness. Các luồng nghiệp vụ Telemedicine và KPI MT1–MT3 tiếp tục theo lộ trình và tiêu chí riêng trong [PROJECT.md](../../PROJECT.md).

### Ma trận nghiệm thu

| Tiêu chí | Kết quả | Bằng chứng |
| --- | --- | --- |
| FR-001 | PASS | T003–T005, T015–T017. Quickstart, cấu hình mẫu, lockfile và clean checkout. |
| FR-002 | PASS | T006, T008, T010, T012, T014. Kiểm tra cấu hình thiếu/sai và làm sạch lỗi. |
| FR-003 | PASS | T008–T012, T016. Browser qua API và dịch vụ đến PostgreSQL thật, phân biệt 200, 503 và lỗi truy cập. |
| FR-004 | PASS | T006–T007, T011–T014, T017. Lệnh kiểm thử có tài liệu, CI xanh và CI đỏ có kiểm soát. |
| FR-005 | PASS | T002, T015–T016. Quickstart dẫn đến ranh giới thực tế và OpenAPI chung. |
| FR-006 | PASS | T001, T016. Kiểm kê Git ban đầu và quyết định tạo mới có truy vết. |
| SC-001 | PASS | T016–T017. Clean checkout Windows 10 x64 chạy smoke qua ba lớp với HTTP 200. |
| SC-002 | PASS | T012, T014, T017. Đạt 5/5 tình huống quy định và 0 lần xuất hiện canary trong log/artifact đã rà. |
| SC-003 | PASS | T014, T017. CI xanh chạy đủ gate và CI đỏ dừng đúng assertion kiểm thử. |
| SC-004 | PASS | T001–T002, T015–T016. Xác nhận 3/3 ranh giới, 1/1 OpenAPI và 1 quyết định tạo mới. |

## Dependencies & Execution Order

- **Cổng chung** — T001 → T002 → T003.
- **US1** — BE T004 → T006 → T008 → T010. FE T005 → T007 → T009 → T011. T012 chờ cả hai nhánh.
- **US2** — T013 chờ code/test từ hai nhánh theo dependency riêng. T014 chờ T012, T013 và quyền GitHub.
- **US3** — T012 → T015 → T016. Có thể nghiệm thu US3 khi SC-003 đang chờ quyền, với lượt thực hiện được điều phối để không trùng chủ sở hữu.
- **Bàn giao** — T017 chờ bằng chứng của cả ba story.

## Thứ tự bàn giao — User Story 1

Theo chiến lược Backend First, Codex hoàn thành T004 → T006 → T008 → T010 trước. Sau khi backend được review và merge vào nhánh chính, Antigravity pull code rồi triển khai T005 → T007 → T009 → T011 theo contract đã chốt. T012 dùng stack thật sau khi ráp nối. US2 có một chủ sở hữu workflow và cần bộ test từ hai nhánh. US3 có thể được rà mà không phụ thuộc lượt CI từ xa.

## Implementation Strategy

MVP kỹ thuật là US1 qua T012. Sau đó thu bằng chứng CI và xác nhận điểm mở rộng để nghiệm thu toàn bộ feature.

| Yêu cầu | Kiểm chứng |
| --- | --- |
| FR-001–003 / SC-001 | T003, T004–T005, T008–T012 |
| FR-002–004 / SC-002 | T006–T012, T014 |
| FR-004 / SC-003 | T006–T007, T011, T013–T014 |
| FR-005–006 / SC-004 | T001–T002, T015–T016 |
