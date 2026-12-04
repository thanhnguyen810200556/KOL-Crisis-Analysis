import hashlib
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

METADATA_DIR = ROOT / "data" / "metadata"
OUTPUT_DIR = ROOT / "results" / "collection"

INPUT_FILE = METADATA_DIR / "pilot_posts.csv"
OUTPUT_FILE = OUTPUT_DIR / "crawl_manifest.csv"

REQUIRED_COLUMNS = [
    "event_id",
    "post_id",
    "post_url",
    "author_name",
    "posted_at",
]

TRACKING_PARAMS = {
    "fbclid",
    "mibextid",
    "ref",
    "refsrc",
    "__tn__",
    "__cft__",
    "rdid",
}


def normalize_url(value):
    url = str(value).strip()

    try:
        parsed = urlsplit(url)
    except ValueError:
        return ""

    host = (parsed.hostname or "").lower()

    if parsed.scheme not in {"http", "https"}:
        return ""

    allowed_hosts = {
        "facebook.com",
        "www.facebook.com",
        "m.facebook.com",
        "web.facebook.com",
    }

    if host not in allowed_hosts:
        return ""

    query = [
        (key, val)
        for key, val in parse_qsl(parsed.query)
        if key.lower() not in TRACKING_PARAMS and not key.lower().startswith("utm_")
    ]

    return urlunsplit(
        (
            "https",
            "www.facebook.com",
            parsed.path.rstrip("/"),
            urlencode(sorted(query)),
            "",
        )
    )


def create_post_key(url):
    # Internal identifier, not a Facebook post ID
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]

    return f"pk_{digest}"


def main():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(INPUT_FILE)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(INPUT_FILE, dtype=str, keep_default_na=False)

    missing = set(REQUIRED_COLUMNS) - set(df.columns)

    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")

    df["post_url"] = df["post_url"].map(normalize_url)

    invalid = df["post_url"].eq("")

    if invalid.any():
        raise ValueError(f"Invalid URLs: {invalid.sum()}")

    df["post_key"] = df["post_url"].map(create_post_key)

    # One key per distinct normalized URL.
    if df["post_key"].duplicated().any():
        raise ValueError("Duplicate normalized post URLs detected")

    # Unresolved ID stays missing, not a shared fake ID.
    df["post_id"] = df["post_id"].replace({"post_id_unresolved": ""})

    df["collection_status"] = "pending"
    df["collection_method"] = ""
    df["notes"] = ""

    columns = [
        "post_key",
        "post_id",
        "event_id",
        "post_url",
        "author_name",
        "posted_at",
        "collection_status",
        "collection_method",
        "notes",
    ]

    df[columns].to_csv(OUTPUT_FILE, index=False, encoding="utf-8-sig")

    print(f"Manifest created: {OUTPUT_FILE}")
    print(f"Total posts: {len(df)}")
    print(f"Total events: {df['event_id'].nunique()}")
    print("Unresolved post IDs:", df["post_id"].eq("").sum())


if __name__ == "__main__":
    main()
