from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Input / output
PILOT_POSTS_FILE = ROOT / "data" / "metadata" / "pilot_posts.csv"
POSTS_FILE = ROOT / "data" / "metadata" / "posts.csv"
RAW_COMMENTS_FILE = ROOT / "data" / "raw" / "comments_raw.csv"
CRAWL_LOG_FILE = ROOT / "logs" / "crawl_log.csv"
STATE_FILE = ROOT / "auth" / "storage_state.json"

# Sampling
MAX_COMMENTS_PER_POST = 100  # Pilot: tối đa 100 top-level/bài
SAMPLING_MODE_TARGET = "all_comments"  # ghi vào crawl_log nếu ép được

# Tốc độ (giây): chậm và ngẫu nhiên để giảm rủi ro khóa tài khoản
DELAY_BETWEEN_POSTS = (20, 40)
DELAY_BETWEEN_SCROLLS = (1.5, 3.0)
MAX_SCROLL_ROUNDS = 60  # chặn vòng lặp vô hạn
STALL_ROUNDS_TO_STOP = 4  # 4 lần cuộn không thêm bình luận mới thì dừng

# Trình duyệt
HEADLESS = False  # False để quan sát và xử lý khi gặp checkpoint
LOCALE = "vi-VN"
TIMEZONE_ID = "Asia/Ho_Chi_Minh"

OVERSAMPLE_FACTOR = 2
SAMPLE_SEED = 42


MAX_SCROLL_ROUNDS = 80
STALL_ROUNDS_TO_STOP = 6
DELAY_BETWEEN_SCROLLS = (2.5, 4.0)
