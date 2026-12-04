from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

METADATA = ROOT / "data" / "metadata"
RAW = ROOT / "data" / "raw" / "comments_raw.csv"
OUTPUT = ROOT / "results" / "collection"

OUTPUT.mkdir(parents=True, exist_ok=True)


def read_csv(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def main():
    posts = read_csv(METADATA / "posts.csv")
    pilot = read_csv(METADATA / "pilot_posts.csv")
    events = read_csv(METADATA / "events.csv")
    comments = read_csv(RAW)

    print("\n=== COLLECTION AUDIT ===")
    print("Total posts:", len(posts))
    print("Total raw comments:", len(comments))
    print("Duplicate comment IDs:", comments["comment_id"].duplicated().sum())

    print("\n=== PILOT STATUS ===")
    print(pilot["crawl_status"].value_counts())

    for name, frame in [("pilot", pilot), ("all", posts)]:
        print(f"\n=== POST ENGAGEMENT: {name} ===")
        for col in ["reaction_count", "comment_count", "share_count"]:
            values = pd.to_numeric(frame[col], errors="coerce")
            print(col, int((values.notna() & values.ge(0)).sum()), "/", len(frame))
    print("\n=== MISSING VALUES ===")

    for col in [
        "comment_id",
        "post_id",
        "comment_text",
        "commented_at",
        "reaction_count",
    ]:
        missing = comments[col].str.strip().eq("").sum()
        rate = missing / max(len(comments), 1) * 100
        print(f"{col}: {missing} ({rate:.2f}%)")

    # Kiểm tra khóa ngoại
    valid_posts = posts[~posts["post_id"].isin(["", "post_id_unresolved"])].copy()

    if valid_posts["post_id"].duplicated().any():
        raise ValueError("Duplicate post_id in posts.csv")

    orphan = ~comments["post_id"].isin(valid_posts["post_id"])
    print("\nOrphan comments:", orphan.sum())

    # Liên kết bình luận với sự kiện
    df = comments.merge(
        valid_posts[["post_id", "event_id"]],
        on="post_id",
        how="left",
        validate="many_to_one",
    )

    df = df.merge(
        events[["event_id", "start_date", "end_date"]],
        on="event_id",
        how="left",
        validate="many_to_one",
    )

    # Chuẩn hóa thời gian Việt Nam
    timestamp = pd.to_datetime(
        df["commented_at"], format="mixed", errors="coerce", utc=True
    )

    comment_date = (
        timestamp.dt.tz_convert("Asia/Ho_Chi_Minh").dt.tz_localize(None).dt.normalize()
    )

    start = pd.to_datetime(df["start_date"], errors="coerce")

    end = start + pd.Timedelta(days=14)

    df["valid_timestamp"] = timestamp.notna()

    df["in_window"] = comment_date.ge(start) & comment_date.le(end)

    df["outside_window"] = (
        df["valid_timestamp"] & start.notna() & end.notna() & ~df["in_window"]
    )

    # Thống kê theo sự kiện
    report = (
        df.groupby("event_id")
        .agg(
            raw_comments=("comment_id", "size"),
            unique_comments=("comment_id", "nunique"),
            collected_posts=("post_id", "nunique"),
            valid_timestamps=("valid_timestamp", "sum"),
            in_window=("in_window", "sum"),
            outside_window=("outside_window", "sum"),
        )
        .reset_index()
    )

    report = events[["event_id", "event_type"]].merge(report, on="event_id", how="left")

    count_cols = [
        "raw_comments",
        "unique_comments",
        "collected_posts",
        "valid_timestamps",
        "in_window",
        "outside_window",
    ]

    report[count_cols] = report[count_cols].fillna(0).astype(int)

    report["missing_timestamp"] = report["raw_comments"] - report["valid_timestamps"]

    report["pilot_event"] = report["event_id"].isin(pilot["event_id"])

    report.to_csv(OUTPUT / "collection_audit.csv", index=False, encoding="utf-8-sig")

    print("\n=== PILOT EVENT SUMMARY ===")
    print(report[report["pilot_event"]].to_string(index=False))

    print("\n=== TIME WINDOW ===")
    print("Valid timestamps:", df["valid_timestamp"].sum())
    print("Inside T+14:", df["in_window"].sum())
    print("Outside T+14:", df["outside_window"].sum())

    print("\nSaved:", OUTPUT / "collection_audit.csv")


if __name__ == "__main__":
    main()
