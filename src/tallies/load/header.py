"""Find the header row(s) of a raw sheet."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tallies.load.parse import parse_date, parse_number

SCAN_ROWS = 20
TEXT_SHARE = 0.6


@dataclass
class HeaderInfo:
    start_row: int  # -1 when no header was found
    n_rows: int
    names: list[str]


def _nonempty(row: list[Any]) -> list[Any]:
    return [v for v in row if v is not None and str(v).strip()]


def _is_text(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip()) and parse_number(v) is None and parse_date(v) is None


def _text_share(row: list[Any]) -> float:
    vals = _nonempty(row)
    return sum(_is_text(v) for v in vals) / len(vals) if vals else 0.0


def _looks_grouped(row: list[Any]) -> bool:
    """A parent header row has blanks or repeated neighbours (filled merged cells)."""
    if any(v is None for v in row):
        return True
    return any(a == b for a, b in zip(row, row[1:]))


def _unique(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for i, n in enumerate(names):
        n = n.strip() or f"column_{i + 1}"
        if n in seen:
            seen[n] += 1
            n = f"{n}_{seen[n]}"
        else:
            seen[n] = 1
        out.append(n)
    return out


def detect_header(cells: list[list[Any]]) -> HeaderInfo:
    width = max((len(r) for r in cells), default=0)
    if width == 0:
        return HeaderInfo(-1, 0, [])
    need = max(1, -(-width // 2))  # ceil(width / 2)
    for r in range(min(SCAN_ROWS, len(cells))):
        row = cells[r]
        if len(_nonempty(row)) < need or _text_share(row) < TEXT_SHARE:
            continue
        nxt = cells[r + 1] if r + 1 < len(cells) else None
        if nxt is None or len(_nonempty(nxt)) < max(1, need // 2 if width > 1 else 1):
            continue
        two = (
            _looks_grouped(row)
            and _text_share(nxt) >= TEXT_SHARE
            and r + 2 < len(cells)
            and _text_share(cells[r + 2]) < TEXT_SHARE
        )
        if not two:
            return HeaderInfo(r, 1, _unique([str(v) if v is not None else "" for v in row]))
        names, parent = [], None
        for p, c in zip(row, nxt):
            p = str(p).strip() if p is not None else ""
            c = str(c).strip() if c is not None else ""
            if p:
                parent = p
            elif c and parent:
                p = parent
            if p and c and p != c:
                names.append(f"{p} / {c}")
            else:
                names.append(p or c)
        return HeaderInfo(r, 2, _unique(names))
    return HeaderInfo(-1, 0, [])
