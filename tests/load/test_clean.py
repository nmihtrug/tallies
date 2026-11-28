from datetime import datetime

import pytest

from tallies.load.clean import NoTableError, clean_table, is_subtotal_row
from tallies.load.read import RawTable

HEAD = ["Mã đơn", "Giờ", "Khách", "Món", "Thành tiền"]


def raw(rows, sheet="S"):
    return RawTable(name="t", sheet=sheet, cells=rows)


@pytest.mark.parametrize("row,expected", [
    (["TỔNG NGÀY 09/04", None, None, 1_500_000], True),
    ([None, "tổng 01/05", None, 900_000], True),
    (["Total", None, None, 42], True),
    (["Subtotal:", "", "", 10], True),
    (["Tổng cộng", None, None, 99], True),
    (["DH01", "Tống Văn Minh", "Cà phê", 35_000], False),
    (["DH02", "Lan", "Công tắc điện", 120_000], False),
    (["Tống", None, None, None], False),
])
def test_is_subtotal_row(row, expected):
    assert is_subtotal_row(row) is expected


def test_clean_drops_subtotals_and_checks_invariant():
    df, rep = clean_table(raw([
        ["Ngày", "Món", "Thành tiền"],
        ["09/04/2026", "Cà phê", 35000],
        ["09/04/2026", "Trà", 30000],
        ["10/04/2026", "Bánh", 20000],
        ["10/04/2026", "Cà phê", 35000],
        ["TỔNG", None, 120000],
    ]))
    assert len(df) == 4
    drops = [a for a in rep.actions if a.kind == "drop_subtotal"]
    assert len(drops) == 1 and drops[0].rows == [5]
    assert rep.invariants and rep.invariants[0]["ok"] is True


def test_subtotal_invariant_mismatch_is_reported():
    _, rep = clean_table(raw([
        ["Món", "Tiền"], ["A", 10], ["B", 20], ["Tổng", 999],
    ]))
    assert rep.invariants[0]["ok"] is False


def test_exact_duplicates_dropped_and_logged_when_rows_have_ids():
    df, rep = clean_table(raw([
        ["Mã đơn", "Món", "Tiền"], ["DH1", "A", 10], ["DH1", "A", 10], ["DH2", "B", 20],
    ]))
    assert len(df) == 2
    [dup] = [a for a in rep.actions if a.kind == "drop_duplicate"]
    assert dup.rows == [2]


def test_identical_rows_without_ids_are_kept_and_flagged():
    df, rep = clean_table(raw([
        ["Date", "Item", "Qty"], ["2026-01-03", "Latte", 2], ["2026-01-03", "Latte", 2], ["2026-01-04", "Tea", 1],
    ]))
    assert len(df) == 3
    assert not [a for a in rep.actions if a.kind == "drop_duplicate"]
    [flag] = [a for a in rep.actions if a.kind == "flag_duplicate"]
    assert flag.rows == [2]


def test_ffill_order_id_not_datetime():
    t = datetime(2026, 4, 9, 8, 30)
    df, rep = clean_table(raw([
        HEAD,
        ["DH01", t, "Lan", "Cà phê", 35000],
        [None, t, None, "Bánh mì", 20000],
        ["DH02", t, "Minh", "Trà", 30000],
    ]))
    assert df["Mã đơn"].tolist() == ["DH01", "DH01", "DH02"]
    ffills = [a for a in rep.actions if a.kind == "ffill"]
    assert [a.column for a in ffills] == ["Mã đơn"]
    assert df["Khách"].tolist()[1] is None


def test_money_and_date_coercion():
    df, rep = clean_table(raw([
        ["Ngày", "Tiền"],
        [45000, "2tr150"],
        ["09/04/2026", "150k"],
        ["10/04/2026", "1.200.000đ"],
    ]))
    assert str(df["Tiền"].dtype) == "float64"
    assert df["Tiền"].tolist() == [2_150_000, 150_000, 1_200_000]
    assert str(df["Ngày"].dtype).startswith("datetime64")
    assert df["Ngày"].tolist()[:2] == [datetime(2023, 3, 15), datetime(2026, 4, 9)]
    assert {a.column for a in rep.actions if a.kind == "coerce"} == {"Ngày", "Tiền"}


def test_text_column_with_few_numbers_stays_text():
    df, _ = clean_table(raw([["Mã"], ["A1"], ["B2"], ["123"], ["C3"], ["D4"]]))
    assert df["Mã"].tolist() == ["A1", "B2", "123", "C3", "D4"]


def test_no_table_error_title_only():
    with pytest.raises(NoTableError, match="Sheet1"):
        clean_table(raw([["BÁO CÁO"]], sheet="Sheet1"))


def test_no_table_error_all_subtotals():
    with pytest.raises(NoTableError, match="Tong"):
        clean_table(raw([["Món", "Tiền"], ["Tổng", 10], ["Total", 20]], sheet="Tong"))


def test_report_text_and_dict():
    _, rep = clean_table(raw([["Mã", "Món", "Tiền"], ["1", "A", "10k"], ["1", "A", "10k"], ["Total", None, 10000]]))
    text = rep.to_text()
    assert "drop_duplicate" in text and "drop_subtotal" in text
    assert rep.to_dict()["table"] == "t"
