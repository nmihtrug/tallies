from tallies.text import fold, tokens


def test_fold_strips_accents_and_d_bar():
    assert fold("  Tổng  Đơn ") == "tong don"
    assert fold("Cà phê sữa") == "ca phe sua"


def test_tokens_split_on_non_word():
    assert tokens("Cà phê, sữa-đá") == ["ca", "phe", "sua", "da"]
