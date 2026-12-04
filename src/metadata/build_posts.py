import re
from datetime import datetime, timedelta
from urllib.parse import (
    urlsplit,
    urlunsplit,
    parse_qsl,
    urlencode,
)

import pandas as pd

from src.metadata.config import (
    SOURCE_FILE,
    METADATA_DIR,
    RESULTS_DIR,
    CANDIDATE_SHEET,
    TARGET_POSTS_PER_EVENT,
    PREFERRED_DISTINCT_PAGES,
    VALID_SOURCE_TYPES,
    VALID_POST_TYPES,
    TIMEZONE,
)

POST_COLUMNS = [
    "post_id",
    "event_id",
    "post_url",
    "author_name",
    "source_type",
    "post_type",
    "post_text",
    "posted_at",
    "reaction_count",
    "comment_count",
    "share_count",
    "crawled_at",
    "crawl_status",
]

REQUIRED_COLUMNS = [
    "candidate_id",
    "event_id",
    "post_id",
    "post_url",
    "author_name",
    "posted_at",
    "source_type",
    "post_type",
    "access_status",
    "relevance_status",
]

TRACKING_PARAMS = {
    "fbclid",
    "mibextid",
    "ref",
    "refsrc",
    "__tn__",
    "__cft__",
    "rdid",
    "set",
    "type",
}

NUMERIC_POST_ID_RE = re.compile(r"^\d+(?:_\d+)?$")
UNRESOLVED_POST_ID = "post_id_unresolved"
EXCEL_EPOCH = datetime(1899, 12, 30).date()

# Đặt True nếu muốn cho phép giữ link /share/... sau khi làm sạch param;
# đặt False nếu bắt buộc phải resolve /share/... thủ công trước.
ALLOW_SHARE_URLS = True


def clean(value):
    if pd.isna(value):
        return ""

    return str(value).strip()


def get_clamped_target_posts():
    try:
        raw_target = int(TARGET_POSTS_PER_EVENT)
    except (TypeError, ValueError):
        raw_target = 5
    return max(5, min(8, raw_target))


def is_numeric_post_id(value):
    return bool(NUMERIC_POST_ID_RE.fullmatch(clean(value)))


def is_valid_post_id(value):
    val = clean(value)
    return val == UNRESOLVED_POST_ID or is_numeric_post_id(val)


def normalize_url(url):
    try:
        parsed = urlsplit(clean(url))
    except ValueError:
        return ""

    host = (parsed.hostname or "").lower()

    if parsed.scheme not in {"http", "https"}:
        return ""

    if host not in {
        "facebook.com",
        "www.facebook.com",
        "m.facebook.com",
        "web.facebook.com",
    }:
        return ""

    path = parsed.path.rstrip("/")

    if not path:
        return ""

    if path.startswith("/share/") and not ALLOW_SHARE_URLS:
        return ""

    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=False)
        if key not in TRACKING_PARAMS and not key.startswith("utm_")
    ]

    return urlunsplit(
        (
            "https",
            "www.facebook.com",
            path,
            urlencode(sorted(query)),
            "",
        )
    )


def parse_post_date(value):
    raw = clean(value)
    if not raw:
        return "", None

    # 1. Trường hợp Excel lưu ngày dưới dạng số serial (ví dụ 44891)
    if re.fullmatch(r"\d+(?:\.\d+)?", raw):
        try:
            serial_days = int(float(raw))
            if 20000 <= serial_days <= 60000:
                day = EXCEL_EPOCH + timedelta(days=serial_days)
                return day.strftime("%Y-%m-%d"), day
        except ValueError:
            pass

    # 2. Chuẩn hóa dấu gạch chéo sang gạch ngang nếu là YYYY/MM/DD
    normalized_slash = re.sub(
        r"^(\d{4})/(\d{1,2})/(\d{1,2})(.*)$",
        lambda m: f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}{m.group(4)}",
        raw,
    )

    # 3. Định dạng ngày thuần YYYY-MM-DD hoặc YYYY-M-D
    m_ymd = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", normalized_slash)
    if m_ymd:
        try:
            formatted = (
                f"{int(m_ymd.group(1)):04d}-"
                f"{int(m_ymd.group(2)):02d}-"
                f"{int(m_ymd.group(3)):02d}"
            )
            day = datetime.strptime(formatted, "%Y-%m-%d").date()
            return formatted, day
        except ValueError:
            return "", None

    # 4. Định dạng DD/MM/YYYY hoặc DD-MM-YYYY
    m_dmy = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", raw)
    if m_dmy:
        try:
            day = datetime(
                int(m_dmy.group(3)),
                int(m_dmy.group(2)),
                int(m_dmy.group(1)),
            ).date()
            return day.strftime("%Y-%m-%d"), day
        except ValueError:
            return "", None

    # 5. ISO datetime (có hoặc không có timezone, có dấu cách hoặc 'T')
    iso_candidate = normalized_slash.replace(" ", "T", 1)
    if iso_candidate.endswith("Z"):
        iso_candidate = iso_candidate[:-1] + "+00:00"

    try:
        timestamp = datetime.fromisoformat(iso_candidate)
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=TIMEZONE)
        else:
            timestamp = timestamp.astimezone(TIMEZONE)

        return timestamp.isoformat(), timestamp.date()
    except ValueError:
        return "", None


def select_diverse_posts(group):
    # Ưu tiên bài nằm trong window (in_window=True) trước bài outside_window (in_window=False).
    group = group.sort_values(
        ["in_window", "local_date", "has_numeric_post_id", "post_id", "candidate_id"],
        ascending=[False, True, False, True, True],
    ).copy()

    group["author_key"] = (
        group["author_name"]
        .str.casefold()
        .str.replace(r"\s+", " ", regex=True)
        .str.strip()
    )

    # Round-robin ordering across publishing pages, keeping all eligible posts.
    group["source_round"] = group.groupby("author_key").cumcount()

    selected = group.sort_values(
        [
            "in_window",
            "source_round",
            "local_date",
            "has_numeric_post_id",
            "post_id",
            "candidate_id",
        ],
        ascending=[False, True, True, False, True, True],
    )

    return selected


def main():
    target_posts_per_event = get_clamped_target_posts()

    RESULTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    events = pd.read_csv(
        METADATA_DIR / "events.csv",
        dtype=str,
        keep_default_na=False,
    )

    candidates = pd.read_excel(
        SOURCE_FILE,
        sheet_name=CANDIDATE_SHEET,
        dtype=str,
        keep_default_na=False,
    )

    candidates.columns = candidates.columns.str.strip()

    missing = set(REQUIRED_COLUMNS) - set(candidates.columns)

    if missing:
        raise ValueError(f"Missing candidate columns: {missing}")

    candidates = candidates.apply(lambda col: col.map(clean))

    has_original_url = "original_url" in candidates.columns

    candidates = candidates.loc[
        candidates["candidate_id"].ne("")
        | (
            candidates["original_url"].ne("")
            if has_original_url
            else candidates["post_url"].ne("")
        )
    ].copy()

    if (
        candidates["candidate_id"].eq("").any()
        or candidates["candidate_id"].duplicated().any()
    ):
        raise ValueError("Missing or duplicate candidate_id")

    event_map = events.set_index("event_id").to_dict("index")

    today = datetime.now(TIMEZONE).date()

    eligible = []
    audit = []

    def add_audit(row, status, reason):
        audit.append(
            {
                "candidate_id": row["candidate_id"],
                "event_id": row["event_id"],
                "post_id": row["post_id"],
                "status": status,
                "reason": reason,
            }
        )

    for _, row in candidates.iterrows():
        event = event_map.get(row["event_id"])
        reasons = []
        in_window = True

        if event is None:
            reasons.append("unknown_event")
            in_window = False
        else:
            ver_status = clean(event.get("verification_status", "")).lower()
            if ver_status != "verified":
                reasons.append("event_not_verified")

            try:
                start = datetime.strptime(clean(event["start_date"]), "%Y-%m-%d").date()

                end = datetime.strptime(clean(event["end_date"]), "%Y-%m-%d").date()

                if end >= today:
                    reasons.append("observation_window_incomplete")

            except ValueError:
                start = end = None
                reasons.append("invalid_event_window")

        if row["access_status"].lower() != "public":
            reasons.append("not_confirmed_public")

        if row["relevance_status"].lower() != "relevant":
            reasons.append("not_confirmed_relevant")

        if not row["author_name"]:
            reasons.append("missing_author")

        if not is_valid_post_id(row["post_id"]):
            reasons.append("missing_or_invalid_post_id")

        raw_url = row["post_url"] or (row["original_url"] if has_original_url else "")
        url = normalize_url(raw_url)

        if not url:
            reasons.append("invalid_or_unresolved_url")

        if row["source_type"] not in VALID_SOURCE_TYPES:
            reasons.append("invalid_source_type")

        if row["post_type"] not in VALID_POST_TYPES:
            reasons.append("invalid_post_type")

        timestamp, local_date = parse_post_date(row["posted_at"])

        if local_date is None:
            reasons.append("invalid_or_missing_posted_at")
            in_window = False
        elif event is not None and start and end:
            in_window = bool(start <= local_date <= end)

        if reasons:
            add_audit(
                row,
                "excluded",
                "|".join(reasons),
            )
            continue

        record = row.to_dict()

        record["post_url"] = url
        record["posted_at"] = timestamp
        record["local_date"] = local_date
        record["in_window"] = in_window
        record["has_numeric_post_id"] = is_numeric_post_id(row["post_id"])

        eligible.append(record)

    valid = pd.DataFrame(eligible)

    selected_groups = []

    if not valid.empty:
        # Sort by candidate_id first so duplicate numeric post_id keeps the first row.
        valid = valid.sort_values("candidate_id").copy()

        duplicate_mask = valid["has_numeric_post_id"] & valid["post_id"].duplicated()

        for _, row in valid[duplicate_mask].iterrows():
            add_audit(
                row,
                "excluded",
                "duplicate_post",
            )

        valid = valid.loc[~duplicate_mask].copy()

        for event_id, group in valid.groupby("event_id"):
            selected = select_diverse_posts(group)
            selected_groups.append(selected)

            for _, row in selected.iterrows():
                add_audit(row, "selected", "")

    if selected_groups:
        posts = pd.concat(
            selected_groups,
            ignore_index=True,
        )
    else:
        posts = pd.DataFrame(columns=POST_COLUMNS)

    # Collection fields remain empty in Stage 1.
    for col in [
        "post_text",
        "reaction_count",
        "comment_count",
        "share_count",
        "crawled_at",
    ]:
        posts[col] = ""

    posts["crawl_status"] = "pending"

    posts = posts[POST_COLUMNS]

    posts.to_csv(
        METADATA_DIR / "posts.csv",
        index=False,
        encoding="utf-8",
    )

    audit_df = pd.DataFrame(
        audit,
        columns=[
            "candidate_id",
            "event_id",
            "post_id",
            "status",
            "reason",
        ],
    )

    audit_df.to_csv(
        RESULTS_DIR / "audit_stage1.csv",
        index=False,
        encoding="utf-8-sig",
    )

    coverage = []

    for _, event in events.iterrows():
        group = posts.loc[posts["event_id"] == event["event_id"]]

        count = len(group)

        distinct_pages = group["author_name"].str.casefold().str.strip().nunique()

        coverage.append(
            {
                "event_id": event["event_id"],
                "event_type": event["event_type"],
                "verification_status": (event["verification_status"]),
                "target_posts": target_posts_per_event,
                "selected_posts": count,
                "distinct_pages": distinct_pages,
                "missing_posts": max(
                    0,
                    target_posts_per_event - count,
                ),
                "quota_met": (count >= target_posts_per_event),
                "diversity_met": (distinct_pages >= PREFERRED_DISTINCT_PAGES),
            }
        )

    coverage_df = pd.DataFrame(coverage)

    coverage_df.to_csv(
        RESULTS_DIR / "event_coverage.csv",
        index=False,
        encoding="utf-8-sig",
    )

    print(f"Target posts per event (clamped 5..8): {target_posts_per_event}")
    print(f"Candidates: {len(candidates)}")
    print(f"Selected posts: {len(posts)}")

    print("\nAudit summary:")
    print(audit_df["status"].value_counts())

    if not audit_df.empty:
        excl = audit_df.loc[audit_df["status"] == "excluded", "reason"]
        if not excl.empty:
            print("\nTop exclusion reasons:")
            print(excl.value_counts().head(10))

    print("\nEvents requiring more posts:")
    print(
        coverage_df.loc[
            coverage_df["missing_posts"] > 0,
            ["event_id", "missing_posts"],
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
