from pathlib import Path
from zoneinfo import ZoneInfo

# Project paths
ROOT = Path(__file__).resolve().parents[2]

METADATA_DIR = ROOT / "data" / "metadata"

SOURCE_FILE = METADATA_DIR / "source" / "links_stage1_working.xlsx"

RESULTS_DIR = ROOT / "results"


# Research configuration
WINDOW_DAYS = 14

TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")

TARGET_EVENTS = 36

TARGET_POSTS_PER_EVENT = 5

PREFERRED_DISTINCT_PAGES = 3

TARGET_POSTS = TARGET_EVENTS * TARGET_POSTS_PER_EVENT


# Allowed values
VALID_EVENT_TYPES = {
    "drama",
    "positive",
}

VALID_VERIFICATION_STATUS = {
    "pending",
    "verified",
    "rejected",
}

VALID_SOURCE_TYPES = {
    "official",
    "news",
    "community",
}

VALID_POST_TYPES = {
    "text",
    "photo",
    "video",
    "reel",
}

CANDIDATE_SHEET = "Post_Candidates"

MEMBER_SHEETS = {
    "_Thanh": "Thanh",
    "_Luan": "Luân",
    "_Nga": "Nga",
}

VALID_ACCESS_STATUS = {
    "pending",
    "public",
    "unavailable",
    "restricted",
}

VALID_RELEVANCE_STATUS = {
    "pending",
    "relevant",
    "irrelevant",
}

PILOT_EVENTS_PER_CLASS = 2
