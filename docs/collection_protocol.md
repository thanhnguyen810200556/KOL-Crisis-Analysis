# QUY TRÌNH THU THẬP DỮ LIỆU (DATA COLLECTION PROTOCOL)

**Phiên bản:** 1.0

## 1. Phạm vi nghiên cứu

- **Nền tảng:** Facebook.
- **Thiết kế nghiên cứu:** Nghiên cứu hồi cứu (Retrospective Study).
- **Đối tượng nghiên cứu:** 36 KOL thuộc 6 nhóm ngành.
- **Phân loại sự kiện:** Sự kiện tiêu cực (Drama) và sự kiện tích cực (Positive).
- **Khoảng thời gian nghiên cứu dự kiến:** 2022–2026.
- Chỉ đưa các sự kiện có đầy đủ thời gian quan sát vào bộ dữ liệu chính thức.

## 2. Xác minh sự kiện

- Mỗi sự kiện phải có ít nhất 2 nguồn thông tin độc lập để xác minh.
- Việc phân loại sự kiện (Drama/Positive) phải được thực hiện độc lập với quan điểm hoặc thái độ thể hiện trong phần bình luận.
- **Ngày mốc (Anchor Date):** Là ngày đầu tiên sự kiện được công khai và có nguồn thông tin xác thực.
- Trạng thái xác minh sự kiện bao gồm:
  - `Pending`: Đang chờ xác minh.
  - `Verified`: Đã xác minh.
  - `Rejected`: Bị từ chối, không đủ điều kiện đưa vào nghiên cứu.

## 3. Khoảng thời gian quan sát

- **Ngày bắt đầu (Start Date):** Bằng ngày mốc (Anchor Date).
- **Ngày kết thúc (End Date):** Bằng ngày mốc cộng thêm 14 ngày.
- Cả ngày bắt đầu và ngày kết thúc đều được tính vào khoảng thời gian quan sát (tổng cộng 15 ngày theo lịch).
- **Múi giờ áp dụng:** Asia/Ho_Chi_Minh (UTC+07:00).
- Nếu cần kéo dài khoảng thời gian quan sát, thay đổi phải được áp dụng thống nhất cho toàn bộ nghiên cứu trước khi tiến hành thí nghiệm chính thức.

## 4. Lựa chọn bài đăng

- **Số lượng mục tiêu:** 5 bài đăng Facebook công khai cho mỗi sự kiện.
- Ưu tiên lựa chọn bài đăng từ ít nhất 3 trang hoặc tài khoản đăng tải khác nhau.
- Bài đăng phải có nội dung liên quan trực tiếp đến sự kiện được nghiên cứu.
- Thời điểm đăng bài phải nằm trong khoảng thời gian quan sát đã xác định.
- Không lựa chọn các bài đăng trùng lặp.
- Việc lựa chọn bài đăng không được phụ thuộc vào thái độ, quan điểm hoặc nội dung bình luận.
- Đối với những sự kiện không thu thập đủ số lượng bài đăng yêu cầu, cần ghi nhận tình trạng thiếu dữ liệu và lý do loại trừ (nếu có).

## 5. Quản lý và kiểm soát dữ liệu

- **Google Sheets:** Được sử dụng làm nguồn dữ liệu chính (Working Source of Truth) để quản lý và cập nhật thông tin nghiên cứu.
- **Excel:** Các bản sao dữ liệu (Excel Snapshots) được sử dụng làm đầu vào cho quy trình xử lý metadata.
- **CSV:** Các tệp dữ liệu đầu ra phải có khả năng tái tạo (Reproducible), bảo đảm kết quả nhất quán khi thực hiện lại cùng một quy trình.
- Không tự ý thay thế các giá trị dữ liệu bị thiếu bằng giá trị 0.
- Không thu thập thông tin nhận dạng cá nhân của người bình luận nếu không thực sự cần thiết cho mục tiêu nghiên cứu.
- Toàn bộ quá trình thu thập và xử lý dữ liệu phải tuân thủ các quyền truy cập, chính sách và điều khoản sử dụng của nền tảng Facebook.

---

**Ghi chú:** Quy trình này được áp dụng thống nhất cho toàn bộ các nhóm KOL và sự kiện trong phạm vi nghiên cứu nhằm bảo đảm tính nhất quán, khả năng kiểm chứng và khả năng tái lập của bộ dữ liệu.
