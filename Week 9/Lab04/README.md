# Lab 04 — Blue-Green Routing theo Cohort

Triển khai Practice 4: Cùng URL `POST /orders` điều hướng tới `v1_create_order` (200) hoặc `v2_create_order` (201) theo thứ tự ưu tiên:
1. Header `X-Cohort` thuộc `{"beta", "internal"}` → `v2`
2. `account_id` thuộc allow-list `{"acct_42", "acct_99"}` → `v2`
3. Hash bucket xác định `md5(account_id) % 100 < V2_PERCENT` → `v2`, còn lại `v1`.

Response gắn header `X-Order-Handler: v1 | v2`.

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
# 1. Cohort beta -> v2 (HTTP 201)
curl -i -X POST -H "X-Cohort: beta" -H "Content-Type: application/json" -d '{"account_id":"any","amount":10}' http://localhost:5000/orders

# 2. Allow-list acct_42 -> v2 (HTTP 201)
curl -i -X POST -H "Content-Type: application/json" -d '{"account_id":"acct_42","amount":25}' http://localhost:5000/orders

# 3. Ordinary account (5% bucket)
curl -i -X POST -H "Content-Type: application/json" -d '{"account_id":"acct_user_1","amount":15}' http://localhost:5000/orders
```
