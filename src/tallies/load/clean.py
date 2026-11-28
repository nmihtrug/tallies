"""Turn a raw sheet into a typed DataFrame plus a report of every change made."""

from __future__ import annotations

import re
from datetime import date, datetime, time
from typing import Any

import pandas as pd

from tallies.load.header import detect_header
from tallies.load.parse import parse_date, parse_money, parse_time_of_day
from tallies.load.read import RawTable
from tallies.load.report import CleaningAction, CleaningReport
from tallies.load.variants import cluster_variants
from tallies.text import fold, tokens

COERCE_SHARE = 0.8
INVARIANT_TOL = 0.005

# Accented Vietnamese / English words may stand alone ("Tổng", "Total").
_SUBTOTAL = re.compile(r"^\s*(tổng cộng|tổng số|tổng|cộng|grand total|sub-total|subtotal|total)\b(.*)$", re.I)
# Unaccented spellings collide with names ("Tống" -> "tong", "Công" -> "cong"), so they need a marker after them.
_SUBTOTAL_PLAIN = re.compile(r"^\s*(tong cong|tong|cong)\b(.*)$", re.I)
_MARKER = re.compile(r"^\s*(:|\d|(ngày|ngay|tháng|thang|năm|nam|day|month|year|tuần|tuan|week)\b)", re.I)
_DATE_HINT = {"ngay", "date", "time", "thoi", "gio", "thang", "day", "month", "datetime", "timestamp"}


class NoTableError(Exception):
    def __init__(self, sheet: str, why: str):
        self.sheet, self.why = sheet, why
        super().__init__(f"sheet {sheet!r}: {why}")


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, float) and v != v)


def _subtotal_label(v: Any) -> bool:
    if not isinstance(v, str):
        return False
    s = v.strip().lower()
    m = _SUBTOTAL.match(s)
    if m and (not m.group(2).strip() or _MARKER.match(m.group(2))):
        return True
    m = _SUBTOTAL_PLAIN.match(s)
    return bool(m and m.group(2).strip() and _MARKER.match(m.group(2)))


def is_subtotal_row(values: list[Any]) -> bool:
    cells = [v for v in values if not _blank(v)]
    labels = [v for v in cells if _subtotal_label(v)]
    if not labels:
        return False
    other_text = [v for v in cells if isinstance(v, str) and v not in labels and parse_money(v) is None]
    return not other_text or len(cells) <= len(values) / 2


_ID_PAIRS = {("ma", "don"), ("ma", "hd"), ("ma", "hoa"), ("so", "don"), ("so", "hd"), ("so", "hoa")}
_ID_FOLLOWERS = {"id", "no", "number", "nr", "code", "ref"}


def _is_id_column(name: str) -> bool:
    """Name-based: 'Mã đơn', 'Số HĐ', 'Order ID', 'Invoice No', 'Staff ID', 'Mã'. Token match, not substring,
    so 'Order Total', 'Recorder' and 'Mã giảm giá' are not ids."""
    toks = tokens(name)
    if not toks:
        return False
    if "id" in toks or toks == ["ma"] or tuple(toks[:2]) in _ID_PAIRS:
        return True
    return toks[0] in ("order", "invoice", "receipt", "bill") and (len(toks) == 1 or toks[1] in _ID_FOLLOWERS)


def _looks_like_ids(values: list[Any]) -> bool:
    """Ids written once per record: at least two values, nearly all distinct."""
    vals = [str(v).strip() for v in values if not _blank(v)]
    return len(vals) >= 2 and len(set(vals)) >= 0.9 * len(vals)


def _check_subtotals(rows: list[list[Any]], is_sub: list[bool], src: list[int], names: list[str]) -> list[dict]:
    out = []
    for c, name in enumerate(names):
        since_last, since_start, numeric = 0.0, 0.0, True
        for row, sub, s in zip(rows, is_sub, src):
            v = row[c] if c < len(row) else None
            if _blank(v):
                continue
            if sub:
                exp = parse_money(v)
                if exp is not None and numeric and not isinstance(v, (datetime, date)):
                    ok = any(abs(got - exp) <= max(1.0, abs(exp) * INVARIANT_TOL) for got in (since_last, since_start))
                    out.append({"column": name, "row": s, "expected": exp,
                                "got": since_last, "ok": ok})
                since_last = 0.0
                continue
            x = parse_money(v) if not isinstance(v, (datetime, date)) else None
            if x is None:
                numeric = False
            else:
                since_last += x
                since_start += x
    return out


def _coerce(series: list[Any], name: str) -> tuple[str, list[Any], list[int]]:
    """Return (kind, values, failed positions). kind is 'datetime', 'number' or 'text'."""
    vals = [(i, v) for i, v in enumerate(series) if not _blank(v)]
    if not vals:
        return "text", [None] * len(series), []
    n = len(vals)
    time_hint = bool({"gio", "hour", "time", "clock"} & set(tokens(name)))
    if time_hint or any(isinstance(v, time) for _, v in vals):
        clock = {i: parse_time_of_day(v) for i, v in vals}
        if sum(t is not None for t in clock.values()) >= COERCE_SHARE * n and not any(
                isinstance(v, (datetime, date)) for _, v in vals):
            out = [None if clock.get(i) is None else clock[i].strftime("%H:%M" if not clock[i].second else "%H:%M:%S")
                   for i in range(len(series))]
            return "time", out, [i for i, t in clock.items() if t is None]
    date_evidence = any(isinstance(v, (datetime, date)) or (isinstance(v, str) and parse_date(v)) for _, v in vals)
    name_hint = bool(_DATE_HINT & set(tokens(name)))
    if date_evidence or name_hint:
        parsed = {i: parse_date(v) for i, v in vals}
        if sum(p is not None for p in parsed.values()) >= COERCE_SHARE * n:
            out = [parsed.get(i) for i in range(len(series))]
            return "datetime", out, [i for i, p in parsed.items() if p is None]
    parsed = {i: (None if isinstance(v, (datetime, date)) else parse_money(v)) for i, v in vals}
    if sum(p is not None for p in parsed.values()) >= COERCE_SHARE * n:
        out = [parsed.get(i) for i in range(len(series))]
        return "number", out, [i for i, p in parsed.items() if p is None]
    return "text", [None if _blank(v) else (v if isinstance(v, str) else str(v)).strip() for v in series], []


def clean_table(raw: RawTable) -> tuple[pd.DataFrame, CleaningReport]:
    report = CleaningReport(table=raw.name)
    head = detect_header(raw.cells)
    if head.start_row < 0:
        raise NoTableError(raw.sheet, "no header row found (need a row of column names followed by data)")
    names = head.names
    first = head.start_row + head.n_rows
    rows = [(list(r) + [None] * len(names))[: len(names)] for r in raw.cells[first:]]
    src = list(range(first, first + len(rows)))

    empty = [s for r, s in zip(rows, src) if all(_blank(v) for v in r)]
    keep = [(r, s) for r, s in zip(rows, src) if not all(_blank(v) for v in r)]
    if empty:
        report.actions.append(CleaningAction("drop_empty", None, empty, f"{len(empty)} empty rows"))

    is_sub = [is_subtotal_row(r) for r, _ in keep]
    report.invariants = _check_subtotals([r for r, _ in keep], is_sub, [s for _, s in keep], names)
    subs = [s for (r, s), sub in zip(keep, is_sub) if sub]
    if subs:
        report.actions.append(CleaningAction("drop_subtotal", None, subs, f"{len(subs)} subtotal/total rows"))
    keep = [(r, s) for (r, s), sub in zip(keep, is_sub) if not sub]
    if not keep:
        raise NoTableError(raw.sheet, "no data rows left after removing empty and subtotal rows")

    for c, name in enumerate(names):
        if not _is_id_column(name):
            continue
        if any(isinstance(r[c], (datetime, date)) for r, _ in keep) or not _looks_like_ids([r[c] for r, _ in keep]):
            continue
        filled, last = [], None
        for r, s in keep:
            if _blank(r[c]):
                if last is not None and any(not _blank(v) for i, v in enumerate(r) if i != c):
                    r[c] = last
                    filled.append(s)
            else:
                last = r[c]
        if filled:
            report.actions.append(CleaningAction("ffill", name, filled, "continuation rows took the id from the row above"))

    seen, dups, uniq = set(), [], []
    for r, s in keep:
        key = tuple(repr(v) for v in r)
        if key in seen:
            dups.append(s)
        else:
            seen.add(key)
            uniq.append((r, s))
    if dups and any(_is_id_column(n) for n in names):
        report.actions.append(CleaningAction("drop_duplicate", None, dups, f"{len(dups)} exact duplicate rows"))
        keep = uniq
    elif dups:
        report.actions.append(CleaningAction(
            "flag_duplicate", None, dups,
            f"{len(dups)} rows repeat an earlier row exactly; kept, because without an id column a repeat "
            "may be a real second sale"))

    data: dict[str, Any] = {}
    for c, name in enumerate(names):
        col = [r[c] for r, _ in keep]
        kind, values, failed = _coerce(col, name)
        had_strings = any(isinstance(v, str) and not _blank(v) for v in col)
        if kind == "datetime":
            data[name] = pd.to_datetime(pd.Series(values, dtype="object"))
        elif kind == "number":
            data[name] = pd.Series(values, dtype="float64")
        elif kind == "time":
            data[name] = pd.Series(values, dtype="object")
        else:
            mapping = cluster_variants([v for v in values if v is not None])
            if mapping:
                changed = [keep[i][1] for i, v in enumerate(values) if v in mapping]
                pairs = "; ".join(f"{k!r} -> {v!r}" for k, v in sorted(mapping.items()))
                report.actions.append(CleaningAction("variant_merge", name, changed, pairs))
                values = [mapping.get(v, v) for v in values]
            data[name] = pd.Series(values, dtype="object")
        if kind == "time" or (kind != "text" and (had_strings or failed)):
            bad = [keep[i][1] for i in failed]
            detail = "parsed as time of day (HH:MM)" if kind == "time" else f"parsed as {kind}" + (f"; {len(bad)} values could not be parsed and were set empty" if bad else "")
            report.actions.append(CleaningAction("coerce", name, bad, detail))
    return pd.DataFrame(data), report
