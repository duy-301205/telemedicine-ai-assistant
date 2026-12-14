# Telemedicine AI – Demo Cloud Deployment Plan & Guide

> **Môi trường:** Cloud Demo nghiên cứu (0 đồng/tháng – Free Tier). Không dùng cho lâm sàng Production.
> **Nhánh triển khai:** `codex/update`

## 1. Kiến trúc triển khai

```text
Browser (HTTPS)
  └── Vercel Hobby (Frontend SPA + /api/* External Rewrites)
        └── Render Free Web Service (FastAPI, Python 3.12, single worker)
              ├── Supabase PostgreSQL Free (Session Pooler IPv4, port 5432, SSL require)
              ├── Cloudflare R2 Standard (Private bucket: telemedicine-demo, S3 API via boto3)
              └── Google Gemini API (gemini-3.5-flash-lite, thinking_level=minimal, synthetic allowlist)
```

### Quyết định kiến trúc chính
1. **Same-origin API qua Vercel Rewrites (`frontend/vercel.json`)**:
   - Giữ nguyên relative `/api/*` paths trên Frontend.
   - Bảo toàn `HttpOnly`, `Secure`, `SameSite=Strict` (`Path=/api/auth`) và CSRF (`Origin` + `X-CSRF-Protection: 1`) mà không cần wildcard CORS.
2. **Storage Abstraction (`STORAGE_PROVIDER=local|r2`)**:
   - `local`: mặc định cho development và automated tests (`PrivateStorage` / `XrayStorage`).
   - `r2`: dùng Cloudflare R2 S3-compatible API (`boto3`) cho Cloud Demo vì Render Free có filesystem tạm thời.
   - Object keys không chứa tên file người dùng hay thông tin định danh bệnh nhân:
     - Medical record PDF: `medical-records/<document_id_hex>.pdf`
     - X-ray PNG: `xrays/<image_id_hex>.png`
   - Không bật Public Access, không tạo presigned/public URL; mọi thao tác đọc đi qua Backend authorization.
3. **HTTP Range cho PDF Viewer & Download**:
   - `GET /api/medical-record/cases/{caseId}/documents/{documentId}/content` hỗ trợ `Accept-Ranges: bytes`, `200 OK`, `206 Partial Content` (`Content-Range`), `416 Range Not Satisfiable`.
   - Với R2, Range request đọc trực tiếp byte range bằng `GetObject(..., Range="bytes=start-end")`.
4. **Supabase PostgreSQL**:
   - Kết nối qua Supavisor Session Pooler (IPv4, port 5432, `sslmode=require`).
   - Driver bắt buộc theo `app.core.config`: `postgresql+psycopg://...` (khi nhập vào Render, đổi tiền tố `postgresql://` thành `postgresql+psycopg://`).
   - Cấu hình pool khuyến nghị cho Render Free: `DB_POOL_SIZE=3`, `DB_CONNECT_TIMEOUT=10`, `DB_STATEMENT_TIMEOUT_MS=10000`.
5. **Gemini & Synthetic Allowlist**:
   - Hỗ trợ `GEMINI_THINKING_LEVEL=minimal` trong `backend/app/core/extraction_config.py`.
   - `backend/synthetic-manifest.cloud.json` (chỉ chứa SHA-256 của HS001 tổng hợp) được đóng gói vào `/app/synthetic-manifest.json` trong Docker image.

## 2. Task Breakdown

| ID | Hạng mục | Trạng thái |
|---|---|---|
| CD-01 | Deployment Readiness Review & Cloud Limits Check | Done |
| CD-02 | Cloudflare R2 Storage Provider (`PrivateStorage` & `XrayStorage`) + HTTP Range `200`/`206`/`416` | Done |
| CD-03 | Backend Cloud Compatibility (`HOST`, `PORT`, `thinking_level=minimal`, DB pool/timeouts, manifest) | Done |
| CD-04 | Render (`backend/Dockerfile`, `backend/.dockerignore`, `render.yaml`) & Vercel (`frontend/vercel.json`) configs | Done |
| CD-05 | Targeted Tests & Local Storage Regression (mocked S3, Range, config, Postgres, frontend build) | Done |
| CD-06 | Cloud Connectivity Smoke Tests (Supabase & R2 non-destructive) | Done |
| CD-07 | Finalize Deployment Guide & Project Owner Dashboard Execution | Ready for Dashboard |

## 3. Giới hạn Free Tier cần lưu ý

- **Render Free Web Service**: 512 MB RAM, < 1 vCPU, tự spin-down sau 15 phút không có traffic, cold start ~1 phút, 750 giờ/tháng, filesystem tạm thời.
- **Vercel Hobby**: External rewrites timeout ~120s. Lưu ý giới hạn request body 4.5 MB của Vercel Functions (cần xác minh thực tế với external rewrites nếu upload file > 4.5 MB; các file demo như HS001 < 4.5 MB hoạt động bình thường).
- **Supabase Free**: Nano compute, 60 direct connections / 200 Supavisor pooler clients, 500 MB database storage.
- **Cloudflare R2 Standard Free**: 10 GB-month storage, 1M Class A ops/tháng, 10M Class B ops/tháng, egress miễn phí.

## 4. Hướng dẫn triển khai từng bước (Project Owner)

### Bước 1 — Bảo mật Supabase Data API
1. Mở **Supabase Dashboard** → Project Settings → **Data API** (hoặc API Settings).
2. Tắt **Data API** (PostgREST) nếu không sử dụng, hoặc thu hồi quyền `anon`/`authenticated` trên schema `public` để các bảng nghiệp vụ không bị truy cập công khai. Không thay đổi quyền của role `postgres` dùng cho Alembic và Backend.

### Bước 2 — Tạo Render Web Service (Backend)
1. Mở **Render Dashboard** → **New +** → **Web Service** (hoặc **Blueprint** dùng `render.yaml`).
2. Kết nối repo GitHub, chọn nhánh `codex/update`, **Plan: Free**, **Region: Singapore**.
3. Cấu hình build/runtime:
   - **Runtime**: `Docker`
   - **Root Directory**: `backend`
   - **Dockerfile Path**: `./Dockerfile`
   - **Docker Build Context**: `.` (trong `backend`)
   - **Health Check Path**: `/api/health/ready`
4. Nhập Environment Variables (lấy giá trị secret từ `.env.cloud.local`, **đổi `postgresql://` thành `postgresql+psycopg://` cho `DATABASE_URL`**):
   - `HOST=0.0.0.0`
   - `DB_POOL_SIZE=3`
   - `DB_CONNECT_TIMEOUT=10`
   - `DB_STATEMENT_TIMEOUT_MS=10000`
   - `DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/postgres?sslmode=require`
   - `STORAGE_PROVIDER=r2`
   - `R2_ACCOUNT_ID=<từ .env.cloud.local>`
   - `R2_ACCESS_KEY_ID=<từ .env.cloud.local>`
   - `R2_SECRET_ACCESS_KEY=<từ .env.cloud.local>`
   - `R2_BUCKET_NAME=telemedicine-demo`
   - `R2_ENDPOINT_URL=<từ .env.cloud.local>`
   - `MEDICAL_RECORD_AI_PROVIDER=gemini`
   - `GEMINI_API_KEY=<từ .env.cloud.local>`
   - `GEMINI_MODEL=gemini-3.5-flash-lite`
   - `GEMINI_THINKING_LEVEL=minimal`
   - `MEDICAL_RECORD_AI_TIMEOUT_SECONDS=30`
   - `MEDICAL_RECORD_AI_MAX_RETRIES=1`
   - `MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST=/app/synthetic-manifest.json`
   - `AUTH_JWT_ISSUER=telemedicine-demo`
   - `AUTH_JWT_AUDIENCE=telemedicine-demo-api`
   - `AUTH_JWT_KEY_HEX=<sinh 64 hex chars ngẫu nhiên>`
   - `AUTH_RATE_HMAC_KEY_HEX=<sinh 64 hex chars ngẫu nhiên khác AUTH_JWT_KEY_HEX>`
   - `AUTH_ORIGIN=https://<tạm-để-placeholder-rồi-cập-nhật-sau-khi-có-URL-Vercel>`
5. Ghi nhận URL Render thực tế, ví dụ `https://<your-service>.onrender.com`.

### Bước 3 — Cập nhật `frontend/vercel.json` và Deploy Vercel (Frontend)
1. Cập nhật `destination` trong `frontend/vercel.json` thành `https://<your-service>.onrender.com/api/:path*` và push lên nhánh `codex/update`.
2. Mở **Vercel Dashboard** → **Add New Project**:
   - **Root Directory**: `frontend`
   - **Framework Preset**: `Vite`
   - **Node.js Version**: `22.x`
   - **Install Command**: `npm ci`
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
   - Không thêm secret vào `VITE_*`.
3. Deploy và ghi nhận URL Vercel thực tế, ví dụ `https://<your-app>.vercel.app`.
4. Quay lại **Render Dashboard** → cập nhật `AUTH_ORIGIN=https://<your-app>.vercel.app` (không có dấu `/` ở cuối) và lưu để Render restart.

### Bước 4 — Chạy Alembic Migration & Bootstrap Admin trên Supabase
Từ máy local (sử dụng URL có `postgresql+psycopg://`, hoặc chạy từ Render Shell nếu có):
```powershell
cd backend
# Đặt $env:DATABASE_URL = "postgresql+psycopg://...&sslmode=require"
$env:DB_CONNECT_TIMEOUT = "10"
$env:DB_STATEMENT_TIMEOUT_MS = "30000"
uv run alembic upgrade head
uv run alembic current --check-heads
```
Sau khi migration thành công, tạo tài khoản `ADMIN` đầu tiên (idempotent, chỉ tạo nếu chưa có ADMIN):
```powershell
$env:DEV_ADMIN_EMAIL = "<admin-email>"
$env:DEV_ADMIN_PASSWORD = "<strong-temp-password>"
uv run python dev_bootstrap.py
```
Sau đó đăng nhập vào website HTTPS bằng tài khoản `ADMIN`, đổi mật khẩu tạm, và tạo tài khoản `DOCTOR` (cho giảng viên) / `STAFF` (nếu cần) qua giao diện Quản lý tài khoản (`/users/new`).

## 5. Redeploy, Rollback & Credential Rotation

- **Redeploy**: Push commit mới lên `codex/update` hoặc bấm **Manual Deploy** trên Render / **Redeploy** trên Vercel. Dữ liệu PostgreSQL (Supabase) và file PDF/X-ray (R2) được giữ nguyên sau redeploy.
- **Rollback**:
  - Frontend/Backend: Chọn deployment/commit trước đó trên Vercel/Render để rollback code.
  - Database: Không tự chạy `alembic downgrade` trên Cloud nếu chưa sao lưu; dùng **Supabase Database Backups** hoặc snapshot trước khi chạy migration mới.
- **Credential Rotation**:
  - Xoay `GEMINI_API_KEY`, `R2_ACCESS_KEY_ID`/`R2_SECRET_ACCESS_KEY`, `DATABASE_URL` password, hoặc `AUTH_JWT_KEY_HEX` trực tiếp trong Render Environment Variables và restart service.
