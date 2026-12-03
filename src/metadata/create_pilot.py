import pandas as pd

from src.metadata.config import (
    METADATA_DIR,
    TARGET_POSTS_PER_EVENT,
    PREFERRED_DISTINCT_PAGES,
    PILOT_EVENTS_PER_CLASS,
)


def read_csv(filename):
    return pd.read_csv(
        METADATA_DIR / filename,
        dtype=str,
        keep_default_na=False,
    )


def main():
    posts = read_csv("posts.csv")
    events = read_csv("events.csv")
    kols = read_csv("kols.csv")

    metadata = events.merge(
        kols[["kol_id", "category"]],
        on="kol_id",
        how="left",
    )

    eligible = []

    for event_id, group in posts.groupby("event_id"):
        if len(group) != TARGET_POSTS_PER_EVENT:
            continue

        pages = group["author_name"].str.casefold().str.strip().nunique()

        if pages < PREFERRED_DISTINCT_PAGES:
            continue

        eligible.append(event_id)

    pool = metadata.loc[
        metadata["event_id"].isin(eligible)
        & metadata["verification_status"].eq("verified")
    ].sort_values("event_id")

    selected_ids = []
    used_categories = set()

    for event_type in ["drama", "positive"]:
        available = pool.loc[pool["event_type"] == event_type].copy()

        if len(available) < PILOT_EVENTS_PER_CLASS:
            raise ValueError(f"Not enough eligible {event_type} events")

        for _ in range(PILOT_EVENTS_PER_CLASS):
            available["category_used"] = available["category"].isin(used_categories)

            available = available.sort_values(
                [
                    "category_used",
                    "event_id",
                ]
            )

            selected = available.iloc[0]

            selected_ids.append(selected["event_id"])

            used_categories.add(selected["category"])

            available = available.loc[available["event_id"] != selected["event_id"]]

    pilot = posts.loc[posts["event_id"].isin(selected_ids)].copy()

    expected = 2 * PILOT_EVENTS_PER_CLASS * TARGET_POSTS_PER_EVENT

    if len(pilot) != expected:
        raise ValueError(f"Expected {expected} pilot posts")

    pilot.to_csv(
        METADATA_DIR / "pilot_posts.csv",
        index=False,
        encoding="utf-8",
    )

    print("Pilot events:")

    print(
        pool.loc[
            pool["event_id"].isin(selected_ids),
            ["event_id", "event_type", "category"],
        ].to_string(index=False)
    )

    print(f"\nPilot posts: {len(pilot)}")


if __name__ == "__main__":
    main()
