# Lab 03 — Sunset Middleware với Decorator `@deprecate_at`

Triển khai Practice 3 (RFC 8594 / RFC 9745):
- Trước ngày sunset: trả response bình thường kèm `Sunset` (RFC 7231 HTTP-date), `Deprecation: true`, `Link: <...>; rel="successor-version"` và ghi log `WARN deprecated_call`.
- Sau ngày sunset: trả `410 Gone` kèm JSON `{"error": "gone", "sunset": ..., "use_instead": ...}`.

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
# Trước sunset (HTTP 200 + Sunset/Deprecation/Link headers)
curl -i http://localhost:5000/api/v1/users/1

# Sau sunset (HTTP 410 Gone)
curl -i http://localhost:5000/api/v0/users/1

# Successor endpoint (v2)
curl -i http://localhost:5000/api/v2/users/1
```
