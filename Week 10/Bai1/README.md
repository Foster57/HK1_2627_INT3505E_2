# Bài 1 — CI/CD & Đóng gói Docker cho Flask API

Triển khai Flask API tối giản phục vụ endpoint kiểm tra sức khỏe `GET /healthz` (trả `200 OK` với JSON `{"status": "ok"}`), đóng gói bằng **multi-stage Dockerfile** chạy Gunicorn dưới tài khoản **non-root (`10001:10001`)**, và tích hợp pipeline **GitHub Actions CI**.

## Cấu trúc thư mục

- `app.py` — Flask application (`GET /` và `GET /healthz`)
- `test_app.py` — Unit tests kiểm tra phản hồi của API
- `Dockerfile` — Multi-stage build (`builder` tạo `/opt/venv` + `runtime` chạy `gunicorn` non-root)
- `.dockerignore` — Chỉ đưa `app.py`, `requirements.txt`, `Dockerfile` vào build context
- `.github/workflows/ci.yml` — Workflow mẫu khi đặt `Bai1` ở thư mục gốc repo (bản active cho monorepo nằm tại `../../.github/workflows/week10-bai1-ci.yml`)

## Chạy kiểm thử cục bộ

```powershell
cd "Week 10/Bai1"
python -m pip install -r requirements.txt
python -m unittest -v
```

## Build & Kiểm tra Container bằng Docker

```powershell
cd "Week 10/Bai1"
$sha = git rev-parse --short HEAD
docker build --tag "flask-api:$sha" .
docker run --rm --publish 127.0.0.1:8000:8000 "flask-api:$sha"
```

Ở một cửa sổ terminal khác:

```powershell
curl.exe -i http://127.0.0.1:8000/healthz
```

## Pipeline GitHub Actions

Mỗi khi push hoặc mở Pull Request có thay đổi trong `Week 10/Bai1/**`, workflow **Week 10 - Bai 1 Flask API CI**:
1. Cài đặt Python 3.12 và chạy `python -m unittest -v`.
2. Build Docker image với tag `flask-api:<git-sha>`.
3. Chạy smoke test container và gọi `curl http://127.0.0.1:8000/healthz` để xác nhận dịch vụ phản hồi HTTP 200.
