# Bài 2 — Bảo mật 4 Lớp cho Flask Social Network API

Triển khai và gia cố bảo mật cho **Social Network API** (tiếp nối bản đặc tả OpenAPI từ [Week6/openapi.yaml](../../Week6/openapi.yaml)), bao gồm các endpoint `POST /auth/login`, `POST /auth/refresh`, `POST /posts`, `GET /posts/{id}`, `PATCH /posts/{id}` và `DELETE /posts/{id}` trên nền SQLite.

Lỗi API trả về theo chuẩn **RFC 7807 (`application/problem+json`)** với mã lỗi `code` rõ ràng và không rò rỉ thông tin nội bộ.

## Bốn lớp bảo vệ (Defense in Depth)

| Lớp bảo vệ | Giải pháp kỹ thuật | Kiểm chứng thực tế |
| --- | --- | --- |
| **1. Secrets Management** | Đọc `JWT_SECRET` từ biến môi trường (`os.environ`), bắt buộc tối thiểu `32 bytes`; cung cấp `.env.example`, tuyệt đối không hardcode khóa. | Ứng dụng dừng ngay khi khởi động (`RuntimeError`) nếu thiếu hoặc khóa quá ngắn. |
| **2. HTTPS & Security Headers** | `Flask-Talisman` ép chuyển hướng HTTP sang HTTPS (`302`), bật `Strict-Transport-Security` (HSTS), `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` và `Cache-Control: no-store`. Loại bỏ `X-Forwarded-Proto` giả mạo khi chạy trực tiếp. | Kiểm tra bằng `curl` trên cả HTTP và HTTPS loopback. |
| **3. Rate Limiting** | `Flask-Limiter` giới hạn `/auth/login` (`5/phút` theo IP), `/auth/refresh` (`10/phút` theo IP), và `POST /posts` (`10/phút` theo `user_id` đã xác thực). | Request tạo bài thứ 11 trả `429 Too Many Requests` kèm header `Retry-After`; user khác vẫn tạo bài bình thường (`201`). |
| **4. JWT, Refresh Rotation, BOLA & Input Validation** | Mật khẩu băm `scrypt` + dummy hash chống dò email qua thời gian phản hồi. Access JWT (`HS256`, TTL 15 phút) kiểm tra `iss`, `aud`, `exp`, `token_use=access` và `scope` (`posts:read`, `posts:write`). Refresh token lưu dạng SHA-256 hash theo `family_id`, xoay vòng 1 lần (`BEGIN IMMEDIATE`); **dùng lại refresh token cũ sẽ thu hồi toàn bộ chuỗi phiên**. Kiểm tra quyền sở hữu đối tượng (BOLA): bài `private` chỉ tác giả hoặc `admin` đọc được, chỉ tác giả mới được sửa/xóa. Kiểm tra chặt `Content-Type`, kích thước body (`64 KB`), kiểu dữ liệu và whitelist trường. | Thiếu/sai token -> `401`, thiếu scope hoặc truy cập trái phép -> `403`, dữ liệu sai -> `400`, reuse refresh token -> `401` + hủy phiên. |

## Cài đặt & Chạy kiểm thử

```powershell
cd "Week 10/Bai2"
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 1. Chạy bộ unit/security tests với pytest
.venv\Scripts\python.exe -m pytest -v

# 2. Chạy kiểm chứng end-to-end bằng curl thật trên HTTP + HTTPS (adhoc TLS)
.venv\Scripts\python.exe verify_curl.py
```

Kết quả thực tế khi chạy `verify_curl.py` được lưu tại [curl-results.txt](curl-results.txt).

## Chạy Server HTTPS để thử nghiệm thủ công

```powershell
cd "Week 10/Bai2"
$env:JWT_SECRET = .venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.venv\Scripts\python.exe -m flask --app app create-user student@example.com
.venv\Scripts\python.exe app.py
```

API lắng nghe tại `https://127.0.0.1:8443` (chứng chỉ tự ký phục vụ môi trường dev):

```powershell
curl.exe -k -i https://127.0.0.1:8443/posts/1
```
