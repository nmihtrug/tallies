"""Describe the cleaned tables for prompts and for decision options."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

import pandas as pd

from tallies.load.clean import _is_id_column
from tallies.text import fold

MAX_CATEGORY_VALUES = 200
FREE_TEXT_LEN = 60
JOIN_OVERLAP = 0.5


@dataclass
class ColumnProfile:
    name: str
    dtype: Literal["number", "datetime", "text"]
    role: Literal["time", "measure", "category", "id", "text"]
    n_distinct: int
    n_null: int
    min: Any = None
    max: Any = None
    samples: list[str] = field(default_factory=list)
    values: list[str] | None = None


@dataclass
class TableProfile:
    name: str
    n_rows: int
    columns: list[ColumnProfile]


@dataclass
class Profile:
    tables: list[TableProfile]
    join_keys: list[tuple[str, str, str, str]] = field(default_factory=list)

    def table(self, name: str) -> TableProfile:
        for t in self.tables:
            if t.name == name:
                return t
        raise KeyError(name)

    def column(self, table: str, col: str) -> ColumnProfile:
        for c in self.table(table).columns:
            if c.name == col:
                return c
        raise KeyError(f"{table}.{col}")

    def max_date(self) -> datetime | None:
        dates = [c.max for t in self.tables for c in t.columns if c.dtype == "datetime" and c.max is not None]
        return max(dates) if dates else None


def _fmt(v: Any) -> str:
    if isinstance(v, (pd.Timestamp, datetime)):
        ts = pd.Timestamp(v)
        return ts.strftime("%Y-%m-%d") if ts == ts.normalize() else ts.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _column(name: str, s: pd.Series) -> ColumnProfile:
    nn = s.dropna()
    n_null = int(len(s) - len(nn))
    if pd.api.types.is_datetime64_any_dtype(s):
        dmin = nn.min().to_pydatetime() if len(nn) else None
        dmax = nn.max().to_pydatetime() if len(nn) else None
        return ColumnProfile(name, "datetime", "time", int(nn.nunique()), n_null, dmin, dmax,
                             [_fmt(v) for v in nn.drop_duplicates().head(5)])
    if pd.api.types.is_numeric_dtype(s):
        return ColumnProfile(name, "number", "measure", int(nn.nunique()), n_null,
                             float(nn.min()) if len(nn) else None, float(nn.max()) if len(nn) else None,
                             [_fmt(v) for v in nn.drop_duplicates().head(5)])
    texts = nn.astype(str)
    counts = texts.value_counts()
    n_distinct = int(len(counts))
    if _is_id_column(name):
        role = "id"
    elif n_distinct <= MAX_CATEGORY_VALUES and (texts.str.len().mean() if len(texts) else 0) <= FREE_TEXT_LEN:
        role = "category"
    else:
        role = "text"
    values = list(counts.index) if role == "category" else None
    return ColumnProfile(name, "text", role, n_distinct, n_null, None, None, list(counts.index[:5]), values)


def build_profile(tables: dict[str, pd.DataFrame]) -> Profile:
    profs = [TableProfile(n, len(df), [_column(str(c), df[c]) for c in df.columns]) for n, df in tables.items()]
    keys: list[tuple[str, str, str, str]] = []
    names = list(tables)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            for ca in tables[a].columns:
                for cb in tables[b].columns:
                    if fold(str(ca)) != fold(str(cb)) or not (_is_id_column(str(ca)) and _is_id_column(str(cb))):
                        continue
                    va = set(tables[a][ca].dropna().astype(str))
                    vb = set(tables[b][cb].dropna().astype(str))
                    if va and vb and len(va & vb) >= JOIN_OVERLAP * min(len(va), len(vb)):
                        keys.append((a, str(ca), b, str(cb)))
    return Profile(profs, keys)


def _render(p: Profile, n_values: int | None, samples: bool) -> list[str]:
    lines = []
    for t in p.tables:
        lines.append(f'Table "{t.name}" ({t.n_rows} rows)')
        for c in t.columns:
            line = f'- "{c.name}": {c.dtype}, {c.role}'
            if c.dtype in ("number", "datetime") and c.min is not None:
                line += f", range {_fmt(c.min)} .. {_fmt(c.max)}"
            if c.values is not None and n_values != 0:
                shown = c.values if n_values is None else c.values[:n_values]
                more = f" (+{len(c.values) - len(shown)} more)" if len(shown) < len(c.values) else ""
                line += ", values: " + "; ".join(shown) + more
            elif samples and c.samples:
                line += ", e.g. " + "; ".join(c.samples[:3])
            if c.n_null:
                line += f", {c.n_null} empty"
            lines.append(line)
    for a, ca, b, cb in p.join_keys:
        lines.append(f'Join key: "{a}"."{ca}" = "{b}"."{cb}"')
    return lines


def render_profile(p: Profile, max_chars: int = 6000) -> str:
    for n_values, samples in ((None, True), (40, True), (10, True), (3, False), (0, False)):
        text = "\n".join(_render(p, n_values, samples))
        if len(text) <= max_chars:
            return text
    lines = _render(p, 0, False)
    out, total = [], 0
    for i, line in enumerate(lines):
        tail = f"... ({len(lines) - i} more lines not shown)"
        if total + len(line) + 1 + len(tail) > max_chars:
            out.append(tail)
            break
        out.append(line)
        total += len(line) + 1
    return "\n".join(out)
