# Lab 05 — Query/Media-Type Versioning, Dual-Write & Migration Plan

Hoàn thiện các chiến lược versioning còn lại (Query Parameter & Media-Type Negotiation), pattern persistence (Dual-write & Read-then-write) và tài liệu `MIGRATION_PLAN.md` từ `v1` sang `v2`.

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
# Query parameter versioning
curl -i "http://localhost:5000/users/1?version=1"
curl -i "http://localhost:5000/users/1?v=2"

# Media-Type (Accept) versioning
curl -i -H "Accept: application/vnd.acme.user.v1+json" http://localhost:5000/users/1
curl -i -H "Accept: application/vnd.acme.user.v2+json" http://localhost:5000/users/1

# Dual-write khi tạo user mới
curl -i -X POST -H "Content-Type: application/json" -d '{"first_name":"Minh","last_name":"Lê","email":"c@vnu.vn"}' "http://localhost:5000/users?v=2"
```
