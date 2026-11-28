"""Turn answers into comparable keys: rounded numbers, folded text, sets for unordered lists."""

from __future__ import annotations

import unicodedata
from datetime import date, datetime
from typing import Any, Hashable


def _fold(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return " ".join(s.lower().split())


def _atom(v: Any) -> Hashable:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    if isinstance(v, datetime):
        return v.date().isoformat() if v == datetime(v.year, v.month, v.day) else v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if hasattr(v, "item") and callable(v.item):
        return _atom(v.item())
    s = _fold(str(v))
    try:
        return round(float(s.replace(",", "")), 2)
    except ValueError:
        return s


def normalize_value(v: Any, answer_type: str, ordered: bool = False) -> Hashable:
    if v is None:
        return None
    if answer_type == "yes_no" and isinstance(v, str):
        f = _fold(v)
        if f in ("yes", "true", "co", "1"):
            return True
        if f in ("no", "false", "khong", "0"):
            return False
    if isinstance(v, (list, tuple, set, frozenset)):
        items = [_atom(x) for x in v if x is not None]
        return tuple(items) if ordered else frozenset(items)
    return _atom(v)
