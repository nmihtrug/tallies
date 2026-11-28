from tallies.load.clean import clean_table
from tallies.load.read import RawTable
from tallies.load.variants import cluster_variants


def test_accent_and_space_variants_merge_to_most_frequent():
    vals = ["Cà phê sữa"] * 3 + ["ca phe sua", "Cà phê  sữa", "Cafe sữa đá"]
    m = cluster_variants(vals)
    assert m == {"ca phe sua": "Cà phê sữa", "Cà phê  sữa": "Cà phê sữa"}


def test_different_digits_never_merge():
    assert cluster_variants(["Size 1", "Size 2", "Size 1"]) == {}


def test_distinct_items_do_not_merge():
    assert cluster_variants(["Bánh mì", "Bánh bao", "Bánh mì"]) == {}


def test_too_many_distinct_values_skipped():
    vals = [f"item {chr(65 + i % 26)}{i}" for i in range(600)]
    assert cluster_variants(vals) == {}


def test_clean_table_applies_and_logs_variant_merge():
    raw = RawTable("t", "S", [["Món", "Tiền"], ["Cà phê sữa", 1], ["Cà phê sữa", 2], ["ca phe sua", 3]])
    df, rep = clean_table(raw)
    assert df["Món"].tolist() == ["Cà phê sữa"] * 3
    [a] = [a for a in rep.actions if a.kind == "variant_merge"]
    assert a.column == "Món" and a.rows == [3] and "ca phe sua" in a.detail


def test_person_names_differing_in_short_token_do_not_merge():
    assert cluster_variants(["Nguyễn Văn An", "Nguyễn Văn Anh", "Nguyễn Văn An"]) == {}


def test_long_token_typo_merges():
    assert cluster_variants(["Cappuccino", "Cappuccino", "Capuccino"]) == {"Capuccino": "Cappuccino"}
