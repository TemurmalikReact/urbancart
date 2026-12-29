"""T4: read one POS file into valid rows and rejects."""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import parsing

TWO_PLACES = Decimal("0.01")


@dataclass
class Batch:
    """The result of reading one POS file (given: don't change it)."""
    file_name: str
    rows: list[dict] = field(default_factory=list)       # valid, de-duplicated lines
    rejects: list[tuple[int, str]] = field(default_factory=list)   # (line_number, reason)
    rows_read: int = 0
    duplicates: int = 0


def load_catalog(landing_dir) -> dict[str, str]:
    """sku -> unit ('pcs' or 'kg'). Given."""
    with open(Path(landing_dir) / "catalog" / "products.csv", newline="", encoding="utf-8") as f:
        return {r["sku"].strip().upper(): r["unit"].strip() for r in csv.DictReader(f)}


def _detect_delimiter(header_line: str) -> str:
    return ";" if ";" in header_line else ","


def read_sales_file(path, business_date: dt.date, catalog: dict[str, str]) -> Batch:
    """T4. Read one POS file: valid de-duplicated rows, rejects with line numbers (DATASET.md §2)."""
    file_path = Path(path)
    batch = Batch(file_name=file_path.name)

    with file_path.open("r", newline="", encoding="utf-8") as fh:
        header_line = fh.readline()
        if not header_line:
            return batch
        delimiter = _detect_delimiter(header_line)
        fh.seek(0)
        reader = csv.DictReader(fh, delimiter=delimiter)

        seen_keys: set[tuple[str, int]] = set()
        for line_number, raw_row in enumerate(reader, start=2):
            batch.rows_read += 1

            receipt_id = (raw_row.get("receipt_id") or "").strip()
            line_no_raw = (raw_row.get("line_no") or "").strip()
            sold_at_raw = (raw_row.get("sold_at") or "").strip()
            sku = "".join((raw_row.get("sku") or "").split()).upper()
            qty_raw = (raw_row.get("qty") or "").strip()
            price_raw = (raw_row.get("unit_price") or "").strip()
            discount_raw = (raw_row.get("discount") or "").strip()
            payment = (raw_row.get("payment") or "").strip().upper()

            try:
                line_no = int(line_no_raw)
                if line_no <= 0:
                    raise ValueError("line_no must be positive")
            except ValueError:
                batch.rejects.append((line_number, "BAD_QTY"))
                continue

            # 1. BAD_TIMESTAMP
            try:
                sold_at = parsing.parse_sold_at(sold_at_raw)
            except ValueError:
                batch.rejects.append((line_number, "BAD_TIMESTAMP"))
                continue

            # 2. WRONG_DATE
            if parsing.business_date_of(sold_at) != business_date:
                batch.rejects.append((line_number, "WRONG_DATE"))
                continue

            # 3. UNKNOWN_SKU
            unit = catalog.get(sku)
            if unit is None:
                batch.rejects.append((line_number, "UNKNOWN_SKU"))
                continue

            # 4. BAD_QTY
            try:
                qty = parsing.parse_qty(qty_raw, unit)
            except ValueError:
                batch.rejects.append((line_number, "BAD_QTY"))
                continue

            # 5. BAD_PRICE
            try:
                unit_price = parsing.parse_price(price_raw)
            except ValueError:
                batch.rejects.append((line_number, "BAD_PRICE"))
                continue

            # 6. BAD_DISCOUNT
            try:
                discount = parsing.parse_discount(discount_raw)
            except ValueError:
                batch.rejects.append((line_number, "BAD_DISCOUNT"))
                continue

            key = (receipt_id, line_no)
            if key in seen_keys:
                batch.duplicates += 1
                continue
            seen_keys.add(key)

            amount = (qty * unit_price * (Decimal("1") - discount)).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            )
            batch.rows.append(
                {
                    "receipt_id": receipt_id,
                    "line_no": line_no,
                    "sold_at": sold_at,
                    "sku": sku,
                    "qty": qty,
                    "unit_price": unit_price,
                    "discount": discount,
                    "amount": amount,
                    "payment": payment,
                }
            )

    return batch
