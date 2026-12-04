import csv
import shutil
from datetime import datetime
from pathlib import Path

COLS = "run_id post_key post_id started_at finished_at sampling_mode requested_limit fetched_count status error_reason".split()
OLD = [c for c in COLS if c != "post_key"]


def repair(path):
    path = Path(path)
    if not path.exists() or not path.stat().st_size:
        return
    with path.open(encoding="utf-8-sig", newline="") as f:
        header, *rows = list(csv.reader(f))
    if header not in (COLS, OLD):
        raise ValueError("Unknown log header; no changes made")
    fixed = []
    for i, row in enumerate(rows, 2):
        if len(row) == 9:
            row = row[:1] + [""] + row[1:]
        if len(row) != 10 or row[8] not in ("success", "partial", "failed"):
            raise ValueError(f"Invalid log row {i}; no changes made")
        datetime.fromisoformat(row[3])
        datetime.fromisoformat(row[4])
        int(row[6])
        int(row[7])
        fixed.append(row)
    if header == COLS and fixed == rows:
        return
    backup = path.with_name(
        path.name + "." + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".bak"
    )
    shutil.copy2(path, backup)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        w.writerows(fixed)
    tmp.replace(path)
    print("Log repaired; backup:", backup)


if __name__ == "__main__":
    from src.collection import config as C

    repair(C.CRAWL_LOG_FILE)
