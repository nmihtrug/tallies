from tallies.load.header import detect_header
from tallies.load.read import read_file


def test_header_not_on_first_row(make_xlsx):
    path = make_xlsx([
        ["SỔ BÁN HÀNG THÁNG 4"], [],
        ["Ngày", "Khách", "Món", "Thành tiền"],
        ["09/04/2026", "Lan", "Cà phê", 35000],
        ["09/04/2026", "Minh", "Trà đào", 30000],
    ])
    [t] = read_file(path)
    h = detect_header(t.cells)
    assert h.start_row == 2 and h.n_rows == 1
    assert h.names == ["Ngày", "Khách", "Món", "Thành tiền"]


def test_two_row_header_with_merged_parent(make_xlsx):
    path = make_xlsx([
        ["Date", "Name", "Payment", None],
        [None, None, "Cash", "Transfer"],
        ["2026-04-01", "An", 10, 0],
        ["2026-04-02", "Binh", 0, 25],
    ], merges=["C1:D1", "A1:A2", "B1:B2"])
    [t] = read_file(path)
    h = detect_header(t.cells)
    assert h.start_row == 0 and h.n_rows == 2
    assert h.names == ["Date", "Name", "Payment / Cash", "Payment / Transfer"]


def test_duplicate_and_blank_names():
    cells = [["A", "A", None, "B"], [1, 2, 3, 4], [5, 6, 7, 8]]
    assert detect_header(cells).names == ["A", "A_2", "column_3", "B"]


def test_read_keeps_raw_values_and_names_sheets(make_xlsx):
    path = make_xlsx(None, sheets={
        "Sales": [["Ngày", "Tiền"], [45000, "2tr150"], ["09/04/2026", 35000]],
        "Staff": [["Tên"], ["Lan"]],
    })
    tables = read_file(path)
    assert [t.name for t in tables] == ["book_Sales", "book_Staff"]
    assert tables[0].cells[1] == [45000, "2tr150"]
    assert tables[0].cells[2] == ["09/04/2026", 35000]


def test_read_csv_as_strings(tmp_path):
    p = tmp_path / "data.csv"
    p.write_text("a,b\n1,x\n2,\n", encoding="utf-8")
    [t] = read_file(p)
    assert t.name == "data" and t.cells == [["a", "b"], ["1", "x"], ["2", None]]


def test_read_parquet(tmp_path):
    import duckdb

    p = tmp_path / "t.parquet"
    duckdb.execute(f"COPY (SELECT 1 AS a, 'x' AS b) TO '{p}' (FORMAT parquet)")
    [t] = read_file(p)
    assert t.cells == [["a", "b"], [1, "x"]]


def test_unsupported_extension(tmp_path):
    import pytest

    with pytest.raises(ValueError, match="unsupported"):
        read_file(tmp_path / "x.pdf")
