import re
import unicodedata
import pandas as pd

from src.metadata.config import (
    SOURCE_FILE,
    METADATA_DIR,
    RESULTS_DIR,
    MEMBER_SHEETS,
)

CANDIDATE_COLUMNS = [
    "candidate_id",
    "event_id",
    "target_entity",
    "author_name",
    "original_url",
    "post_url",
    "post_id",
    "posted_at",
    "source_type",
    "post_type",
    "access_status",
    "relevance_status",
    "assignee",
    "source_sheet",
    "source_row",
    "notes",
    "start_date",
    "end_date",
]


def clean(value):
    if pd.isna(value):
        return ""

    return unicodedata.normalize("NFC", str(value)).strip()


def normalize_name(value):
    value = clean(value).casefold()
    return re.sub(r"\s+", " ", value)


def build_event_mapping():
    kols = pd.read_csv(
        METADATA_DIR / "kols.csv",
        dtype=str,
        keep_default_na=False,
    )

    events = pd.read_csv(
        METADATA_DIR / "events.csv",
        dtype=str,
        keep_default_na=False,
    )

    mapping = {}

    for _, kol in kols.iterrows():
        names = [
            kol["kol_name"],
            *kol["aliases"].split("|"),
        ]

        matched = events.loc[
            events["kol_id"] == kol["kol_id"],
            "event_id",
        ].tolist()

        for name in names:
            key = normalize_name(name)

            if key:
                mapping.setdefault(key, set()).update(matched)

    return mapping


def main():
    RESULTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    mapping = build_event_mapping()
    records = []

    for sheet_name, assignee in MEMBER_SHEETS.items():
        df = pd.read_excel(
            SOURCE_FILE,
            sheet_name=sheet_name,
            dtype=str,
            keep_default_na=False,
        )

        df.columns = df.columns.str.strip()

        required = {
            "author_name",
            "target_entity",
            "url",
        }

        missing = required - set(df.columns)

        if missing:
            raise ValueError(f"{sheet_name}: missing {missing}")

        current_target = ""

        for index, row in df.iterrows():
            target = clean(row["target_entity"])
            url = clean(row["url"])

            if target:
                current_target = target

            if not url:
                continue

            matches = mapping.get(
                normalize_name(current_target),
                set(),
            )

            event_id = next(iter(matches)) if len(matches) == 1 else ""

            notes = []

            if not target:
                notes.append("Target inherited from previous row; verify")

            if not event_id:
                notes.append("Manual event mapping required")

            old_date = clean(row.get("Ngày đăng", ""))

            if old_date:
                notes.append(f"Legacy posted date: {old_date}; verify")

            old_note = clean(row.get("Note", ""))

            if old_note:
                notes.append(old_note)

            records.append(
                {
                    "candidate_id": (f"C{len(records) + 1:04d}"),
                    "event_id": event_id,
                    "target_entity": current_target,
                    "author_name": clean(row["author_name"]),
                    "original_url": url,
                    "post_url": "",
                    "post_id": "",
                    "posted_at": "",
                    "source_type": "",
                    "post_type": "",
                    "access_status": "pending",
                    "relevance_status": "pending",
                    "assignee": assignee,
                    "source_sheet": sheet_name,
                    "source_row": index + 2,
                    "notes": " | ".join(notes),
                    "start_date": "",
                    "end_date": "",
                }
            )

    result = pd.DataFrame(
        records,
        columns=CANDIDATE_COLUMNS,
    )

    output = RESULTS_DIR / "post_candidates_import.csv"

    result.to_csv(
        output,
        index=False,
        encoding="utf-8-sig",
    )

    print(f"Candidates: {len(result)}")

    print("\nCandidates by member:")
    print(result["assignee"].value_counts())

    print("\nUnmapped candidates:")
    print(
        result.loc[
            result["event_id"] == "",
            [
                "candidate_id",
                "target_entity",
                "source_sheet",
                "source_row",
            ],
        ].to_string(index=False)
    )

    print(f"\nSaved: {output}")


if __name__ == "__main__":
    main()
