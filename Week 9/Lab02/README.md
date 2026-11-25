# Lab 02 — Header Versioning với Decorator `@api_version`

Triển khai Practice 2: Cùng URL `GET /users/<id>` phục vụ 3 phiên bản (`"1"`, `"2"`, `"2024-06-20"`) thông qua HTTP header `X-API-Version`, mặc định dùng `LATEST = "2"`, trả về `X-API-Version-Served` và trả `400` khi version không được hỗ trợ.

## Chạy server

```bash
python app.py
```

## Chạy test

```bash
pytest -v
```

## Kiểm thử nhanh với curl

```bash
# Default -> newest stable (v2)
curl -i http://localhost:5000/users/1

# v1 explicit
curl -i -H "X-API-Version: 1" http://localhost:5000/users/1

# Dated version
curl -i -H "X-API-Version: 2024-06-20" http://localhost:5000/users/1

# Unsupported version -> HTTP 400
curl -i -H "X-API-Version: 99" http://localhost:5000/users/1
```
