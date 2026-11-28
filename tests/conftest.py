from pathlib import Path

import openpyxl
import pytest


def _make_xlsx(path: Path, sheets: dict[str, list[list]], merges: dict[str, list[str]] | None = None) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
        for rng in (merges or {}).get(name, []):
            ws.merge_cells(rng)
    wb.save(path)
    return path


@pytest.fixture
def make_xlsx(tmp_path):
    def make(rows, merges=None, sheet="S", name="book.xlsx", sheets=None):
        sheets = sheets or {sheet: rows}
        m = {sheet: merges} if merges and not isinstance(merges, dict) else merges
        return _make_xlsx(tmp_path / name, sheets, m)
    return make
