# Migration Plan: User API `v1` → `v2`

## 1. So sánh & Lựa chọn Chiến lược Versioning

| Strategy | Cú pháp | Ưu điểm | Nhược điểm | Phù hợp khi |
|---|---|---|---|---|
| **URI Path** | `/api/v1/users/1` | Dễ debug, browser/CDN thân thiện | Nhân đôi URL space, khó refactor | Public REST API (browser + mobile) |
| **Query Param** | `/users/1?v=2` | Rẻ, dễ A/B cho internal | CDN hay bỏ qua query string | Internal microservice |
| **Custom Header** | `X-API-Version: 2` | URL sạch, tách biệt resource | Browser không gửi tự nhiên, cần `Vary` | B2B SaaS / SDK |
| **Media-Type** | `Accept: application/vnd.acme.user.v2+json` | Đúng tinh thần REST (RFC 9110) | Tốn công định nghĩa media type | Enterprise / Open Banking |

**Justification**: Với Public REST API có cả browser và mobile client, chọn **URI Path + Sunset header** làm kênh chính; với internal/SDK có thể bổ sung **Header / Media-Type** như ở Lab 02 & Lab 05.

---

## 2. 6 Câu hỏi Trọng tâm của Migration Plan

### (1) What changes? (Schema & Behavior Delta)
- **Resource**: `User` (`GET /users/{id}`, `POST /users`)
- **Breaking changes**:
  - Xóa field `full_name` (string) → thay bằng `first_name` + `last_name`.
  - `POST /users` trên `v2` trả HTTP `201` thay vì `200` (hoặc yêu cầu `first_name`/`last_name`).
- **Additive (non-breaking)**:
  - Giữ nguyên `id`, `email`.

### (2) Who is affected? (Audience Inventory)
- Truy xuất access log 90 ngày gần nhất để liệt kê consumer gọi `v1`.
- Phân nhóm:
  - **Tier 1** (top-spender / >5% traffic): liên hệ trực tiếp qua account manager.
  - **Tier 2** (partner tích hợp): gửi email + migration guide + SDK sample.
  - **Tier 3** (long-tail): thông báo qua changelog + `Sunset`/`Deprecation` header.

### (3) When? (Timeline ≥ 180 ngày theo chuẩn Google Cloud / AWS)
- **Pha 1 · Plan (Day 0–14)**: Công bố `CHANGELOG`, release notes, email tới owner account. Tránh sunset vào dịp cao điểm (Black Friday, cuối quý).
- **Pha 2 · Pilot & Instrument (Day 15–60)**: Chuyển 5% beta cohort sang `v2` (Blue-Green routing + Dual-write). Theo dõi latency p95, error rate, adoption %.
- **Pha 3 · Ramp + Warn (Day 60–150)**: Mở rộng sang 100% traffic mới; mọi call `v1` nhận `Sunset`, `Deprecation: true`, `Link: </api/v2/users>; rel="successor-version"`, log `deprecated_call`.
- **Pha 4 · Sunset (Day 150–180+)**: `v1` trả `410 Gone`; archive code `v1` (giữ khả năng rollback/audit log 24 tháng), gỡ khỏi OpenAPI doc.

### (4) How to migrate?
- **Tầng HTTP**: Dùng Strangler Fig / Blue-Green routing (`X-Cohort`, allow-list, hash bucket).
- **Tầng Persistence**: Dùng **Dual-write** khi tạo/cập nhật (`POST /users` ghi cả `V1_STORE` và `V2_STORE`) kết hợp **Read-then-write** để migrate lười (lazy) các cold record khi có request `v2`.
- Cung cấp code sample cho ≥ 3 ngôn ngữ (Python, Node.js, curl).

### (5) How to measure?
- Gắn header `X-API-Version-Served` và metric theo version:
  - Traffic share (`v1` vs `v2` %)
  - Error rate (`4xx`/`5xx`) theo từng version
  - Latency p95 theo từng version
- Báo cáo adoption hàng tuần cho đến khi traffic `v1` < 0.1%.

### (6) How to rollback?
- Có feature flag (`V2_PERCENT = 0` trong `gateway.py`) để chuyển toàn bộ traffic về `v1` trong < 30 giây nếu `v2` tăng error rate.
- Nhờ **Dual-write**, dữ liệu mới tạo trên `v2` vẫn tồn tại đầy đủ ở `V1_STORE`, không mất dữ liệu khi rollback.
