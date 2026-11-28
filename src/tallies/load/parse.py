"""Parsers for the value formats people type into spreadsheets."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any

from tallies.text import fold

_EXCEL_EPOCH = datetime(1899, 12, 30)
_SERIAL_MIN, _SERIAL_MAX = 20000, 80000  # 1954-10-03 .. 2119-01-10

_MILLION = re.compile(r"^(-?\d+(?:[.,]\d+)?)\s*(?:tr|trieu|m)\s*(\d+)?$")
_THOUSAND = re.compile(r"^(-?\d+(?:[.,]\d+)?)\s*(?:k|nghin|ngan)$")
_CURRENCY = re.compile(r"(vnd|dong|usd|₫|\$|đ|d)$")
_NUMBER = re.compile(r"^-?[\d.,]+$")

_DATE_FORMATS_ISO = ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S")
_DAYFIRST = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y")
_MONTHFIRST = ("%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y")
_TIMES = ("", " %H:%M", " %H:%M:%S")


def parse_number(x: Any) -> float | None:
    """Parse a plain number written with '.' or ',' as thousands or decimal separators."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace(" ", "")
    if not s or not _NUMBER.match(s) or not any(c.isdigit() for c in s):
        return None
    neg = s.startswith("-")
    s = s.lstrip("-")
    if "." in s and "," in s:
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        thou = "," if dec == "." else "."
        s = s.replace(thou, "").replace(dec, ".")
    elif "." in s or "," in s:
        sep = "." if "." in s else ","
        parts = s.split(sep)
        if len(parts) > 2 or (len(parts[1]) == 3 and parts[0] not in ("", "0")):
            if not all(len(p) == 3 for p in parts[1:]):
                return None
            s = "".join(parts)
        else:
            s = parts[0] + "." + parts[1]
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def parse_money(x: Any) -> float | None:
    """Parse money such as '2tr150', '1.200.000đ', '150k', '3 triệu'."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = fold(str(x)).replace(" ", "")
    if not s:
        return None
    m = _MILLION.match(s)
    if m:
        base = parse_number(m.group(1).replace(",", ".")) or 0.0
        tail = m.group(2)
        extra = int(tail) * 10 ** (6 - len(tail)) if tail and len(tail) <= 6 else 0
        return base * 1_000_000 + (extra if base >= 0 else -extra)
    m = _THOUSAND.match(s)
    if m:
        base = parse_number(m.group(1).replace(",", "."))
        return None if base is None else base * 1_000
    return parse_number(_CURRENCY.sub("", s))


_HHMM = re.compile(r"^(\d{1,2})[:hH](\d{2})(?::(\d{2}))?$")


def parse_time_of_day(x: Any) -> time | None:
    """A clock time: datetime.time, an Excel day fraction in [0, 1), or 'HH:MM[:SS]' / '9h30'."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, time):
        return x
    if isinstance(x, (int, float)):
        if 0 <= x < 1:
            secs = int(round(float(x) * 86400)) % 86400
            return time(secs // 3600, secs % 3600 // 60, secs % 60)
        return None
    m = _HHMM.match(str(x).strip())
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return time(int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    return None


def parse_date(x: Any, dayfirst: bool = True) -> datetime | None:
    """Parse a date: datetime/date objects, Excel serial numbers, or common strings."""
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, datetime):
        return x
    if isinstance(x, date):
        return datetime(x.year, x.month, x.day)
    if isinstance(x, (int, float)):
        if _SERIAL_MIN <= x <= _SERIAL_MAX:
            return _EXCEL_EPOCH + timedelta(days=float(x))
        return None
    s = str(x).strip()
    if not s:
        return None
    formats = list(_DATE_FORMATS_ISO)
    for base in (_DAYFIRST if dayfirst else _MONTHFIRST):
        formats += [base + t for t in _TIMES]
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None
