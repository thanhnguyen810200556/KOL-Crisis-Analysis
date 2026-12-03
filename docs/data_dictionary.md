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
| end_date            | date   | anchor_date + 14 days        |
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

## 6. Ứng viên bài đăng (Post Candidates)

**Nguồn dữ liệu:** Sheet `Post_Candidates` trong file `links_stage1_working.xlsx`.

| Column           | Type          | Description                              |
| ---------------- | ------------- | ---------------------------------------- |
| candidate_id     | string        | Internal candidate identifier            |
| event_id         | string        | Reference to events.event_id             |
| target_entity    | string        | Original target entity name              |
| author_name      | string        | Publishing page name                     |
| original_url     | string        | Original Facebook URL                    |
| post_url         | string        | Verified Facebook permalink              |
| post_id          | string        | Verified Facebook post identifier        |
| posted_at        | date/datetime | Publication date or timestamp            |
| source_type      | enum          | official, news, community                |
| post_type        | enum          | text, photo, video, reel                 |
| access_status    | enum          | pending, public, unavailable, restricted |
| relevance_status | enum          | pending, relevant, irrelevant            |
| assignee         | string        | Responsible team member                  |
| source_sheet     | string        | Original source sheet                    |
| source_row       | integer       | Original source row                      |
| notes            | string        | Verification notes                       |
| start_date       | date          | Derived from event metadata              |
| end_date         | date          | Derived from event metadata              |
| window_status    | enum          | Derived spreadsheet validation field     |

## 7. Kiểm tra dữ liệu giai đoạn 1 (Stage 1 Audit)

**Đường dẫn:** `results/audit_stage1.csv`

Các trường dữ liệu:

- candidate_id
- event_id
- post_id
- status
- reason

**Các trạng thái kiểm tra được phép sử dụng:**

- `selected`: Bài đăng được chọn vào bộ dữ liệu chính.
- `reserve`: Bài đăng dự phòng.
- `excluded`: Bài đăng bị loại khỏi bộ dữ liệu.

## 8. Độ bao phủ sự kiện (Event Coverage)

**Đường dẫn:** `results/event_coverage.csv`

Các trường dữ liệu:

- event_id
- event_type
- verification_status
- selected_posts
- distinct_pages
- missing_posts
- quota_met
- diversity_met

Bảng này dùng để theo dõi mức độ đáp ứng yêu cầu thu thập dữ liệu của từng sự kiện, bao gồm số lượng bài đăng được chọn, số trang đăng tải khác nhau và việc đáp ứng chỉ tiêu số lượng cũng như tính đa dạng nguồn đăng.

## 9. Danh sách bài đăng thử nghiệm (Pilot Manifest)

**Đường dẫn:** `data/metadata/pilot_posts.csv`

Danh sách bài đăng thử nghiệm cào cùng cấu trúc dữ liệu (schema) với `posts.csv`, nhưng chỉ chứa một tập con gồm 20 bài đăng được chọn từ 4 sự kiện đủ điều kiện.

## 10. Độ chính xác của thời gian đăng bài (Publication Time Precision)

Trong giai đoạn 1 (Stage 1), trường `posted_at` có thể chứa một trong hai dạng dữ liệu:

- Ngày đăng đã được xác minh (định dạng ngày lịch).
- Dấu thời gian theo định dạng ISO 8601.

Không được tự tạo hoặc suy đoán thời gian đăng bài nếu thông tin này không có sẵn hoặc chưa được xác minh.

Mức độ đầy đủ của dữ liệu dấu thời gian (timestamp completeness) sẽ được đánh giá trong giai đoạn thu thập dữ liệu thử nghiệm (Pilot Collection).
