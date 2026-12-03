from datetime import datetime
import unicodedata
import pandas as pd

# ==================================================
# 1. CONFIGURATION
# ==================================================
from src.metadata.config import (
    SOURCE_FILE,
    METADATA_DIR,
    WINDOW_DAYS,
    TIMEZONE,
    VALID_EVENT_TYPES,
    VALID_VERIFICATION_STATUS,
)

OUTPUT_DIR = METADATA_DIR


KOL_COLUMNS = [
    "kol_id",
    "kol_name",
    "category",
    "aliases",
    "entity_type",
]

EVENT_COLUMNS = [
    "event_id",
    "kol_id",
    "event_name",
    "event_type",
    "anchor_date",
    "start_date",
    "end_date",
    "source_url_1",
    "source_url_2",
    "verification_status",
    "assignee",
]

VALID_CATEGORIES = {
    "F&B",
    "Giáo dục & Hướng nghiệp",
    "Beauty & Skincare",
    "Giải trí/Showbiz",
    "Thể thao & Esports",
    "Gia đình & Mẹ và bé",
}

VALID_ENTITY_TYPES = {"individual", "family", "brand", "group"}


# ==================================================
# 2. HELPER FUNCTIONS
# ==================================================


NA_PLACEHOLDERS = {"N/A", "NA", "NONE", "NULL", "-"}


def normalize_text(value):
    """Normalize Unicode, remove outer whitespace, and convert NA placeholders."""
    if pd.isna(value):
        return pd.NA

    value = unicodedata.normalize("NFC", str(value))
    value = value.strip()

    if not value or value.upper() in NA_PLACEHOLDERS:
        return pd.NA

    return value


def read_sheet(sheet_name, required_columns):
    """Read a sheet and check its schema."""
    df = pd.read_excel(
        SOURCE_FILE,
        sheet_name=sheet_name,
        dtype="string",
        keep_default_na=False,
    )

    df.columns = df.columns.str.strip()

    missing_columns = set(required_columns) - set(df.columns)

    if missing_columns:
        raise ValueError(f"{sheet_name}: missing columns " f"{sorted(missing_columns)}")

    df = df[required_columns].copy()

    for column in df.columns:
        df[column] = df[column].map(normalize_text).astype("string")

    return df.dropna(how="all").reset_index(drop=True)


def validate_id(df, column, pattern):
    """Check required, unique and valid IDs."""
    if df[column].isna().any():
        raise ValueError(f"Missing ID: {column}")

    duplicates = df.loc[df[column].duplicated(keep=False), column].tolist()

    if duplicates:
        raise ValueError(f"Duplicate {column}: {duplicates}")

    invalid = ~df[column].str.fullmatch(pattern, na=False)

    if invalid.any():
        raise ValueError(f"Invalid {column}: " f"{df.loc[invalid, column].tolist()}")


def validate_enum(df, column, allowed):
    """Check required categorical values."""
    invalid = ~df[column].isin(allowed)

    if invalid.any():
        raise ValueError(f"Invalid {column}: " f"{df.loc[invalid, column].tolist()}")


# ==================================================
# 3. BUILD KOLS
# ==================================================


def build_kols():
    kols = read_sheet("KOL_Profiles", KOL_COLUMNS)

    kols["kol_id"] = kols["kol_id"].str.upper()
    kols["entity_type"] = kols["entity_type"].str.lower()

    validate_id(kols, "kol_id", r"K\d{3,}")

    if kols["kol_name"].isna().any():
        raise ValueError("Missing kol_name")

    validate_enum(kols, "category", VALID_CATEGORIES)

    validate_enum(kols, "entity_type", VALID_ENTITY_TYPES)

    return kols


# ==================================================
# 4. BUILD EVENTS
# ==================================================


def build_events(kols):
    # start_date and end_date are derived fields.
    # Do not trust manually entered observation windows.

    input_columns = [
        col for col in EVENT_COLUMNS if col not in {"start_date", "end_date"}
    ]

    events = read_sheet("36_Ground_Truth_Events", input_columns)

    events["event_id"] = events["event_id"].str.upper()
    events["kol_id"] = events["kol_id"].str.upper()

    for column in ["event_type", "verification_status"]:
        events[column] = events[column].str.lower()

    validate_id(events, "event_id", r"EV\d{3,}")

    validate_enum(events, "event_type", VALID_EVENT_TYPES)

    validate_enum(events, "verification_status", VALID_VERIFICATION_STATUS)

    # Check foreign keys.
    invalid_fk = events["kol_id"].notna() & ~events["kol_id"].isin(kols["kol_id"])

    if invalid_fk.any():
        raise ValueError(
            "Unknown kol_id in events: "
            f"{events.loc[invalid_fk, 'event_id'].tolist()}"
        )

    # Parse and validate dates.
    original_dates = events["anchor_date"].copy()

    parsed_dates = pd.to_datetime(original_dates, format="mixed", errors="coerce")

    invalid_dates = original_dates.notna() & parsed_dates.isna()

    if invalid_dates.any():
        raise ValueError(
            "Invalid anchor_date: " f"{events.loc[invalid_dates, 'event_id'].tolist()}"
        )

    events["anchor_date"] = parsed_dates.dt.normalize()

    # Calculate observation windows automatically.
    events["start_date"] = events["anchor_date"]

    events["end_date"] = events["anchor_date"] + pd.Timedelta(days=WINDOW_DAYS)

    # Verified events must have complete evidence (source URLs are optional).
    verified = events["verification_status"] == "verified"

    required_for_verified = [
        "kol_id",
        "event_name",
        "anchor_date",
        "assignee",
    ]

    incomplete = verified & events[required_for_verified].isna().any(axis=1)

    if incomplete.any():
        raise ValueError(
            "Incomplete verified events: "
            f"{events.loc[incomplete, 'event_id'].tolist()}"
        )

    # Chỉ kiểm tra định dạng URL nếu ô đó có điền dữ liệu
    for column in ["source_url_1", "source_url_2"]:
        has_url = events[column].notna() & (
            events[column].astype(str).str.strip() != ""
        )
        invalid_url = (
            verified
            & has_url
            & ~events[column].str.match(r"^https?://[^\s]+$", na=False)
        )

        if invalid_url.any():
            raise ValueError(
                f"Invalid {column}: " f"{events.loc[invalid_url, 'event_id'].tolist()}"
            )

    # Chỉ kiểm tra trùng lặp khi cả 2 ô đều có dữ liệu
    both_present = events["source_url_1"].notna() & events["source_url_2"].notna()
    same_source = (
        verified & both_present & events["source_url_1"].eq(events["source_url_2"])
    )

    if same_source.any():
        raise ValueError(
            "Duplicate verification sources: "
            f"{events.loc[same_source, 'event_id'].tolist()}"
        )

    # Report incomplete observation windows.
    today = pd.Timestamp(datetime.now(TIMEZONE).date())

    incomplete_window = events["end_date"] >= today

    if incomplete_window.any():
        print("\n[WARNING] Observation window not completed:")
        print(
            events.loc[incomplete_window, ["event_id", "end_date"]].to_string(
                index=False
            )
        )

    # Format all dates using ISO 8601.
    for column in ["anchor_date", "start_date", "end_date"]:
        events[column] = events[column].dt.strftime("%Y-%m-%d")

    return events[EVENT_COLUMNS]


# ==================================================
# 5. EXPORT METADATA
# ==================================================


def main():
    if not SOURCE_FILE.exists():
        raise FileNotFoundError(f"Source file not found: {SOURCE_FILE}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("Building metadata...")

    kols = build_kols()
    events = build_events(kols)

    # Export only after both tables pass validation.
    kols.to_csv(OUTPUT_DIR / "kols.csv", index=False, encoding="utf-8")

    events.to_csv(OUTPUT_DIR / "events.csv", index=False, encoding="utf-8")

    print("\nMetadata exported successfully.")

    print(f"KOLs: {len(kols)}")
    print(f"Events: {len(events)}")

    print("\nEvent distribution:")
    print(events["event_type"].value_counts())

    print("\nVerification status:")
    print(events["verification_status"].value_counts())

    print("\nKOL category distribution:")
    print(kols["category"].value_counts())


if __name__ == "__main__":
    main()
