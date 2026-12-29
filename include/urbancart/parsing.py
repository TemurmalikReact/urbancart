"""T3: parse the POS values. Every function raises ValueError for a value it can't accept."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Tashkent")

_NUM_RE = re.compile(r"^-?\d+(?:[.,]\d+)?$")
_PCT_RE = re.compile(r"^-?\d+(?:[.,]\d+)?%$")
_ISO_OFFSET_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)
_NAIVE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?$")
_EU_RE = re.compile(r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}:\d{2}(?:\.\d+)?$")


def parse_sold_at(text: str) -> dt.datetime:
    """Parse POS timestamp into timezone-aware Asia/Tashkent datetime."""
    if not isinstance(text, str):
        raise ValueError("Timestamp must be a string")
    s = text.strip()
    if not s:
        raise ValueError("Empty timestamp")

    if _ISO_OFFSET_RE.match(s):
        iso = s[:-1] + "+00:00" if s.endswith("Z") else s
        try:
            parsed = dt.datetime.fromisoformat(iso)
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp: {text!r}") from exc
        if parsed.tzinfo is None:
            raise ValueError(f"Missing timezone offset: {text!r}")
        return parsed.astimezone(TZ)

    if _NAIVE_ISO_RE.match(s):
        try:
            naive = dt.datetime.fromisoformat(s)
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp: {text!r}") from exc
        return naive.replace(tzinfo=TZ)

    if _EU_RE.match(s):
        date_part, time_part = s.split(" ", 1)
        day, month, year = (int(p) for p in date_part.split("."))
        fmt = "%H:%M:%S.%f" if "." in time_part else "%H:%M:%S"
        try:
            t = dt.datetime.strptime(time_part, fmt).time()
            naive = dt.datetime(year, month, day, t.hour, t.minute, t.second, t.microsecond)
        except ValueError as exc:
            raise ValueError(f"Invalid EU timestamp: {text!r}") from exc
        return naive.replace(tzinfo=TZ)

    raise ValueError(f"Unsupported timestamp format: {text!r}")


def business_date_of(ts: dt.datetime) -> dt.date:
    """Business day runs from 04:00 to 03:59:59 next day in Asia/Tashkent."""
    if ts.tzinfo is None:
        local_ts = ts.replace(tzinfo=TZ)
    else:
        local_ts = ts.astimezone(TZ)
    return (local_ts - dt.timedelta(hours=4)).date()


def parse_decimal(text: str) -> Decimal:
    """Parse number with optional '.' or ',' decimal separator; no spaces or thousands seps."""
    if not isinstance(text, str):
        raise ValueError("Decimal must be a string")
    s = text.strip()
    if not s or not _NUM_RE.match(s):
        raise ValueError(f"Invalid decimal: {text!r}")
    normalized = s.replace(",", ".")
    try:
        val = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal: {text!r}") from exc
    if not val.is_finite():
        raise ValueError(f"Non-finite decimal: {text!r}")
    return val


def parse_qty(text: str, unit: str) -> Decimal:
    """Not 0; whole number when unit == 'pcs'. Negative = refund."""
    qty = parse_decimal(text)
    if qty == 0:
        raise ValueError("Quantity cannot be 0")
    if unit == "pcs" and qty != qty.to_integral_value():
        raise ValueError(f"pcs quantity must be a whole number: {text!r}")
    return qty


def parse_price(text: str) -> Decimal:
    """Greater than 0."""
    price = parse_decimal(text)
    if price <= 0:
        raise ValueError(f"Price must be > 0: {text!r}")
    return price


def parse_discount(text: str) -> Decimal:
    """'' -> 0, '0.15' / '0,15' / '15%' -> 0.15. Must be >= 0 and < 1."""
    if not isinstance(text, str):
        raise ValueError("Discount must be a string")
    s = text.strip()
    if s == "":
        return Decimal("0")
    if s.endswith("%"):
        if not _PCT_RE.match(s):
            raise ValueError(f"Invalid percentage discount: {text!r}")
        raw_num = s[:-1].strip().replace(",", ".")
        try:
            val = Decimal(raw_num) / Decimal("100")
        except InvalidOperation as exc:
            raise ValueError(f"Invalid percentage discount: {text!r}") from exc
    else:
        val = parse_decimal(s)

    if not val.is_finite() or val < Decimal("0") or val >= Decimal("1"):
        raise ValueError(f"Discount out of range [0, 1): {text!r}")
    return val
