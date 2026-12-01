import pytest

from tallies.plan.compile import PlanNotApplicable
from tallies.plan.normalize import normalize_plan, resolve_value


def test_repairs_synonyms_and_types(profile):
    raw = {"source": "SALES", "measure": {"agg": "total", "column": "thanh tien"},
           "filters": [{"column": "mon", "op": "=", "value": "Trà"},
                       {"column": "Món", "op": "in", "values": "Sữa"},
                       {"column": "Món", "op": "like", "value": "ca"}],
           "group_by": "Món", "top_k": "3", "answer_type": "string", "order": "DESC"}
    p = normalize_plan(raw, profile)
    assert p.source == "sales"
    assert p.measure.agg == "sum" and p.measure.column == "Thành tiền"
    assert [f.op for f in p.filters] == ["eq", "in", "contains"]
    assert p.filters[0].column == "Món" and p.filters[1].values == ["Sữa"]
    assert p.group_by == ["Món"] and p.top_k == 3 and p.answer_type == "list" and p.order == "desc"
    assert p.repairs


@pytest.mark.parametrize("word,agg", [("average", "avg"), ("mean", "avg"), ("number", "count"),
                                      ("how many", "count"), ("distinct", "count_distinct"), ("maximum", "max")])
def test_agg_synonyms(profile, word, agg):
    p = normalize_plan({"source": "sales", "measure": {"agg": word, "column": "Thành tiền"},
                        "answer_type": "number"}, profile)
    assert p.measure.agg == agg


def test_unknown_source_picks_table_holding_the_columns(profile):
    p = normalize_plan({"measure": {"agg": "count"}, "answer_type": "number", "source": "nope",
                        "filters": [{"column": "Món", "op": "eq", "value": "Trà"}]}, profile)
    assert p.source == "sales"


def test_unknown_source_without_clues_raises(profile):
    with pytest.raises(PlanNotApplicable, match="table"):
        normalize_plan({"measure": {"agg": "count"}, "answer_type": "number", "source": "nope"}, profile)


def test_garbage_raises(profile):
    with pytest.raises(PlanNotApplicable):
        normalize_plan({"foo": 1}, profile)


def test_resolve_value_accentless(profile):
    col = profile.column("sales", "Món")
    assert resolve_value(col, "ca phe").exact == "Cà phê"
    assert resolve_value(col, "CÀ PHÊ").exact == "Cà phê"


def test_resolve_value_near_miss_gives_candidates(profile):
    col = profile.column("sales", "Món")
    r = resolve_value(col, "cafe")
    assert r.exact is None and "Cà phê" in r.candidates


def test_resolve_value_no_values_list(profile):
    r = resolve_value(profile.column("sales", "Thành tiền"), "35000")
    assert r.exact == "35000" and r.candidates == []


@pytest.mark.parametrize("extra,expected", [
    ({}, "number"),
    ({"group_by": ["Món"], "order": "desc", "top_k": 1}, "name"),
    ({"group_by": ["Món"], "order": "desc", "top_k": 3}, "list"),
    ({"time_bucket": ["Ngày", "month"], "top_k": 1}, "name"),
])
def test_missing_answer_type_is_inferred(profile, extra, expected):
    raw = {"source": "sales", "measure": {"agg": "sum", "column": "Thành tiền"}, **extra}
    p = normalize_plan(raw, profile)
    assert p.answer_type == expected and any("answer_type" in r for r in p.repairs)


def test_missing_answer_type_for_ratio_is_percent(profile):
    raw = {"source": "sales", "measure": {"agg": "ratio", "numerator": {"agg": "count"}, "denominator": {"agg": "count"}}}
    assert normalize_plan(raw, profile).answer_type == "percent"


def test_name_with_top_k_above_one_becomes_list(profile):
    raw = {"source": "sales", "measure": {"agg": "sum", "column": "Thành tiền"}, "group_by": ["Món"],
           "order": "desc", "top_k": 3, "answer_type": "name"}
    p = normalize_plan(raw, profile)
    assert p.answer_type == "list" and any("list" in r for r in p.repairs)


def test_missing_join_is_added_when_columns_live_in_a_joinable_table(profile):
    raw = {"source": "sales", "measure": {"agg": "sum", "column": "Thành tiền"}, "answer_type": "number",
           "filters": [{"column": "Khách", "op": "eq", "value": "Lan"}]}
    p = normalize_plan(raw, profile)
    assert p.join is not None and p.join.table == "orders" and p.join.left_on == "Mã đơn"
    assert any("join" in r for r in p.repairs)


def test_no_join_added_when_columns_are_local(profile):
    raw = {"source": "sales", "measure": {"agg": "sum", "column": "Thành tiền"}, "answer_type": "number"}
    assert normalize_plan(raw, profile).join is None


def test_group_by_repeating_the_time_bucket_column_is_dropped(profile):
    plan = normalize_plan({"source": "sales", "measure": {"agg": "sum", "column": "Thành tiền"},
                           "group_by": ["Ngày"], "time_bucket": ["Ngày", "month"], "top_k": 1,
                           "answer_type": "name"}, profile)
    assert plan.group_by == []
    assert plan.time_bucket[0] == "Ngày"


def test_missing_measure_with_group_by_lists_the_groups(profile):
    plan = normalize_plan({"source": "sales", "group_by": ["Món"], "answer_type": "list",
                           "filters": [{"column": "Mã đơn", "op": "eq", "value": "DH01"}]}, profile)
    assert plan.measure.agg == "count"


def test_empty_measure_with_group_by_lists_the_groups(profile):
    plan = normalize_plan({"source": "sales", "group_by": ["Món"], "measure": {}, "answer_type": "list"}, profile)
    assert plan.measure.agg == "count"
