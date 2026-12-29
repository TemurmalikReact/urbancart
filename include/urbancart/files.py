"""T1-T2: find the POS files of a business day and decide whether enough stores have arrived."""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path

_FILE_RE = re.compile(r"^([A-Za-z0-9-]+)(?:_v(\d+))?\.csv$")


def list_sales_files(landing_dir, business_date: dt.date) -> dict[str, Path]:
    """T1. {store_id: path} of the files that count for this business day (DATASET.md §2)."""
    day_dir = Path(landing_dir) / "sales" / business_date.isoformat()
    if not day_dir.is_dir():
        return {}

    best: dict[str, tuple[int, str, Path]] = {}
    for entry in day_dir.iterdir():
        if not entry.is_file():
            continue
        if entry.name.endswith(".part"):
            continue
        m = _FILE_RE.match(entry.name)
        if not m:
            continue
        try:
            if entry.stat().st_size == 0:
                continue
        except OSError:
            continue

        store_id = m.group(1).upper()
        version = int(m.group(2)) if m.group(2) is not None else 1
        prev = best.get(store_id)
        if prev is None or (version, entry.name) > (prev[0], prev[1]):
            best[store_id] = (version, entry.name, entry)

    return {store_id: item[2] for store_id, item in sorted(best.items())}


def expected_stores(landing_dir, business_date: dt.date) -> list[str]:
    """T2. Sorted ids of the stores that are open on this business day (landing/stores.csv)."""
    stores_path = Path(landing_dir) / "stores.csv"
    if not stores_path.is_file():
        return []

    result: list[str] = []
    with stores_path.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            store_id = (row.get("store_id") or "").strip().upper()
            if not store_id:
                continue
            opened_raw = (row.get("opened_on") or "").strip()
            closed_raw = (row.get("closed_on") or "").strip()
            opened_on = dt.date.fromisoformat(opened_raw) if opened_raw else None
            closed_on = dt.date.fromisoformat(closed_raw) if closed_raw else None

            if opened_on is not None and business_date < opened_on:
                continue
            if closed_on is not None and business_date >= closed_on:
                continue
            result.append(store_id)

    return sorted(set(result))


def sales_ready(landing_dir, business_date: dt.date, min_share: float) -> bool:
    """T2. True when files from at least `min_share` of the expected stores have arrived."""
    expected = expected_stores(landing_dir, business_date)
    if not expected:
        return True
    found = list_sales_files(landing_dir, business_date)
    present = sum(1 for sid in expected if sid in found)
    return (present / len(expected)) >= float(min_share)
