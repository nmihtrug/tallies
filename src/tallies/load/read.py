"""Read xlsx/csv/parquet files into raw cell grids, one per sheet."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd


@dataclass
class RawTable:
    name: str
    sheet: str
    cells: list[list[Any]]


def _is_blank(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return isinstance(v, str) and not v.strip()


def _trim(rows: list[list[Any]]) -> list[list[Any]]:
    rows = [[None if _is_blank(v) else v for v in r] for r in rows]
    while rows and all(v is None for v in rows[-1]):
        rows.pop()
    width = max((max((i + 1 for i, v in enumerate(r) if v is not None), default=0) for r in rows), default=0)
    return [(r + [None] * width)[:width] for r in rows]


def _read_xlsx(path: Path) -> list[tuple[str, list[list[Any]]]]:
    wb = openpyxl.load_workbook(path, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        for rng in ws.merged_cells.ranges:
            top = rows[rng.min_row - 1][rng.min_col - 1]
            for r in range(rng.min_row - 1, rng.max_row):
                for c in range(rng.min_col - 1, rng.max_col):
                    rows[r][c] = top
        out.append((ws.title, _trim(rows)))
    return out


def _read_csv(path: Path) -> list[list[Any]]:
    for enc in ("utf-8-sig", "cp1258", "latin-1"):
        try:
            df = pd.read_csv(path, header=None, dtype=str, keep_default_na=False, encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    return _trim(df.values.tolist())


def _read_parquet(path: Path) -> list[list[Any]]:
    import duckdb

    con = duckdb.connect()
    rel = con.execute("SELECT * FROM read_parquet(?)", [str(path)])
    cols = [d[0] for d in rel.description]
    return _trim([cols] + [list(r) for r in rel.fetchall()])


def read_file(path: str | Path) -> list[RawTable]:
    """Read every sheet of a file. Merged cells are filled with their top-left value."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        sheets = _read_xlsx(path)
    elif ext in (".csv", ".tsv", ".txt"):
        sheets = [(path.stem, _read_csv(path))]
    elif ext == ".parquet":
        sheets = [(path.stem, _read_parquet(path))]
    else:
        raise ValueError(f"unsupported file type: {path.suffix} (use .xlsx, .csv or .parquet)")
    many = len(sheets) > 1
    return [RawTable(name=f"{path.stem}_{s}" if many else path.stem, sheet=s, cells=c) for s, c in sheets]
