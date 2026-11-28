from datetime import date, datetime

import pytest

from tallies.load.parse import parse_date, parse_money, parse_number


@pytest.mark.parametrize("raw,expected", [
    ("2tr150", 2_150_000), ("2tr", 2_000_000), ("1.5tr", 1_500_000),
    ("1.200.000đ", 1_200_000), ("1,200,000", 1_200_000), ("150k", 150_000),
    ("1,2k", 1_200), ("12.5", 12.5), (35000, 35000), ("", None), ("abc", None),
    (None, None), ("3 triệu", 3_000_000), ("-50.000", -50_000),
])
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


def test_parse_date_dayfirst_and_serial():
    assert parse_date("09/04/2026") == datetime(2026, 4, 9)
    assert parse_date(45000) == datetime(2023, 3, 15)
    assert parse_date("2026-04-09") == datetime(2026, 4, 9)
    assert parse_date("hello") is None


def test_parse_date_passthrough_and_rejects_small_numbers():
    assert parse_date(date(2026, 1, 2)) == datetime(2026, 1, 2)
    assert parse_date(datetime(2026, 1, 2, 8, 30)) == datetime(2026, 1, 2, 8, 30)
    assert parse_date(12) is None
    assert parse_date(True) is None


def test_parse_number():
    assert parse_number("1.234,5") == 1234.5
    assert parse_number(" 42 ") == 42
    assert parse_number("x") is None
