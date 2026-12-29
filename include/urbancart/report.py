"""T7: the daily report that operations reads every morning."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path


def build_report(conn, business_date: dt.date, expected: list[str], files: dict) -> dict:
    """T7. The report dict of DATASET.md §5."""
    expected_set = {s.upper() for s in expected}
    file_stores = {str(k).upper(): v for k, v in files.items()}

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT store_id, file_name, rows_loaded, rows_rejected, duplicates
            FROM urbancart.load_audit
            WHERE business_date = %s
            ORDER BY store_id
            """,
            (business_date,),
        )
        audit_rows = cur.fetchall()

        cur.execute(
            """
            SELECT reason, COUNT(*)
            FROM urbancart.rejects
            WHERE business_date = %s
            GROUP BY reason
            ORDER BY reason
            """,
            (business_date,),
        )
        reject_rows = cur.fetchall()

        cur.execute(
            """
            SELECT COALESCE(SUM(net_amount), 0)
            FROM urbancart.daily_store_sales
            WHERE business_date = %s
            """,
            (business_date,),
        )
        net_sum = cur.fetchone()[0]

    loaded_stores = sorted(r[0].upper() for r in audit_rows)
    loaded_set = set(loaded_stores)
    missing_stores = sorted(expected_set - loaded_set)

    ignored_files = sorted(
        Path(path).name
        for sid, path in file_stores.items()
        if sid not in expected_set
    )

    rows_loaded = sum(int(r[2]) for r in audit_rows)
    rows_rejected = sum(int(r[3]) for r in audit_rows)
    duplicates = sum(int(r[4]) for r in audit_rows)

    rejects_by_reason = {str(reason): int(cnt) for reason, cnt in reject_rows}
    net_amount_str = f"{Decimal(str(net_sum)).quantize(Decimal('0.01')):.2f}"

    return {
        "business_date": business_date.isoformat(),
        "expected_stores": sorted(expected_set),
        "loaded_stores": loaded_stores,
        "missing_stores": missing_stores,
        "ignored_files": ignored_files,
        "rows_loaded": rows_loaded,
        "rows_rejected": rows_rejected,
        "duplicates": duplicates,
        "rejects_by_reason": rejects_by_reason,
        "net_amount": net_amount_str,
    }
