# DATA DICTIONARY

**Phiên bản:** 1.0

## Quy ước chung

- **File format:** CSV UTF-8.
- **Quy tắc đặt tên cột:** snake_case (chữ thường, các từ phân cách bằng dấu gạch dưới).
- **ID:** Sử dụng kiểu chuỗi (string).
- **Dates:** Định dạng YYYY-MM-DD.
- **Timestamps:** ISO 8601, múi giờ UTC+07:00.
- **Missing values:** Để trống trường dữ liệu.
- **Count fields:** Sử dụng số nguyên không âm.

## 1. kols.csv

**Đường dẫn:** `data/metadata/kols.csv`

| Column      | Type   | Constraint                       |
| ----------- | ------ | -------------------------------- |
| kol_id      | string | PK, unique, required             |
| kol_name    | string | required                         |
| category    | string | required                         |
| aliases     | string | optional                         |
| entity_type | enum   | individual, family, brand, group |

## 2. events.csv

**Đường dẫn:** `data/metadata/events.csv`

| Column              | Type   | Constraint                   |
| ------------------- | ------ | ---------------------------- |
| event_id            | string | PK, unique, required         |
| kol_id              | string | FK to kols.kol_id            |
| event_name          | string | required for verified events |
| event_type          | enum   | drama, positive              |
| anchor_date         | date   | required for verified events |
| start_date          | date   | anchor_date                  |
| end_date            | date   | anchor_date + 7 days         |
| source_url_1        | string | required for verified events |
| source_url_2        | string | required for verified events |
| verification_status | enum   | pending, verified, rejected  |
| assignee            | string | required                     |

## 3. posts.csv

**Đường dẫn:** `data/metadata/posts.csv`

| Column         | Type     | Constraint                        |
| -------------- | -------- | --------------------------------- |
| post_id        | string   | PK, unique, required              |
| event_id       | string   | FK to events.event_id             |
| post_url       | string   | required                          |
| author_name    | string   | required                          |
| source_type    | enum     | official, news, community         |
| post_type      | enum     | text, photo, video, reel          |
| post_text      | string   | nullable before collection        |
| posted_at      | datetime | required for selected posts       |
| reaction_count | integer  | nullable                          |
| comment_count  | integer  | nullable                          |
| share_count    | integer  | nullable                          |
| crawled_at     | datetime | nullable before collection        |
| crawl_status   | enum     | pending, success, partial, failed |

## 4. Mối quan hệ giữa các bảng (Relationships)

- `kols.kol_id` → `events.kol_id` (1\:N): Một KOL có thể liên quan đến nhiều sự kiện.
- `events.event_id` → `posts.event_id` (1\:N): Một sự kiện có thể liên quan đến nhiều bài đăng.
