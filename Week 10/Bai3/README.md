# Bài 3 — Giám sát Flask API theo Mô hình RED (Prometheus & Grafana)

Thiết lập stack giám sát **Flask Orders API** bằng **Docker Compose** gồm 3 dịch vụ:
- **Flask API (`app`)**: sử dụng `prometheus-flask-exporter` để xuất metrics tại `/metrics`, nhóm theo `url_rule` (tránh bùng nổ cardinality theo `order_id`), loại trừ `/healthz` và `/metrics`, cấu hình histogram buckets chi tiết quanh ngưỡng SLO `250 ms`.
- **Prometheus (`prometheus`)**: scrape `app:8000/metrics` mỗi `5s` và đánh giá cảnh báo `FlaskApiHighP95Latency` trong [prometheus/rules.yml](prometheus/rules.yml).
- **Grafana (`grafana`)**: tự động nạp (auto-provisioning) Prometheus datasource và dashboard **Flask API — RED Monitoring** gồm 4 biểu đồ theo cửa sổ trượt `30s`:

| Panel | Ý nghĩa (RED Metrics) |
| --- | --- |
| **Request Rate (req/s)** | Tổng lưu lượng HTTP request mỗi giây (`Rate`) |
| **HTTP 5xx Error Rate (%)** | Tỷ lệ phần trăm request gặp lỗi máy chủ 5xx (`Errors`) |
| **Request Duration p95 (ms)** | Độ trễ phân vị thứ 95 kèm đường ngưỡng cảnh báo đỏ nét đứt `250 ms` (`Duration`) |
| **Request Duration p99 (ms)** | Độ trễ phân vị thứ 99 (`Duration`) |

## Quy tắc cảnh báo (Alert Rule)

`FlaskApiHighP95Latency` chuyển từ `inactive` -> `pending` -> `firing` khi:
- Độ trễ `p95` trong cửa sổ `30s` vượt quá `0.25s` (`250 ms`), **VÀ**
- Lưu lượng đạt tối thiểu `0.5 req/s`, duy trì liên tục trong `15s` (`for: 15s`).

## Hướng dẫn chạy với Docker Compose

```powershell
cd "Week 10/Bai3"
docker compose up -d --build

# Kiểm tra cú pháp cấu hình và rule của Prometheus
docker compose exec -T prometheus /bin/promtool check config /etc/prometheus/prometheus.yml

# Phát tải 4 giai đoạn (baseline -> spike/slow/503 -> recovery -> cooldown) trong 120 giây
python traffic.py --seconds 120
```

- **Flask API**: `http://127.0.0.1:8003/healthz` & `http://127.0.0.1:8003/metrics`
- **Prometheus Targets & Alerts**: `http://127.0.0.1:9093/targets` & `http://127.0.0.1:9093/alerts`
- **Grafana RED Dashboard**: `http://127.0.0.1:3103/d/flask-red/flask-api-red-monitoring`

Khi kết thúc thử nghiệm:

```powershell
docker compose down
```

## Chạy Unit Tests

```powershell
cd "Week 10/Bai3"
pytest -v
```

## Kết quả chạy thực nghiệm (120 giây)

Trong lần chạy `traffic.py --seconds 120`, công cụ gửi tổng cộng **841 requests** (`761` phản hồi `HTTP 200` và `80` phản hồi `HTTP 503`):
- **Đỉnh lưu lượng**: `10.07 req/s` ở giai đoạn cao điểm (Phase 2).
- **Đỉnh tỷ lệ lỗi 5xx**: `16.1%`.
- **Đỉnh độ trễ**: `p95 = 339.5 ms` (vượt ngưỡng `250 ms`), `p99 = 347.9 ms`.
- **Trạng thái cảnh báo `FlaskApiHighP95Latency`**: chuyển sang `pending` rồi `firing` trong suốt giai đoạn tải chậm (12 chu kỳ đánh giá liên tiếp), sau đó tự động quay về `inactive` khi lưu lượng phục hồi ở Phase 3–4.

Biểu đồ kết quả 4 panel RED được lưu tại [dashboard.png](dashboard.png).
