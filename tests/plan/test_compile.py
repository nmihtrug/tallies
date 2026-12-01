import pandas as pd
import pytest

from tallies.plan.compile import PlanNotApplicable, compile_plan, extract_value
from tallies.plan.schema import QueryPlan
from tallies.profile import build_profile
from tallies.store import Store

SUM = {"agg": "sum", "column": "Thành tiền"}


def test_sum_with_eq_filter(run):
    assert run({"source": "sales", "measure": SUM, "answer_type": "number",
                "filters": [{"column": "Món", "op": "eq", "value": "Cà phê"}]}) == 70000


def test_count_distinct(run):
    assert run({"source": "sales", "measure": {"agg": "count_distinct", "column": "Mã đơn"},
                "answer_type": "number"}) == 5


def test_top_group_name(run):
    assert run({"source": "sales", "measure": {"agg": "avg", "column": "Thành tiền"}, "group_by": ["Món"],
                "order": "desc", "top_k": 1, "answer_type": "name"}) == "Cà phê"


def test_top_k_list(run):
    assert run({"source": "sales", "measure": SUM, "group_by": ["Món"], "order": "desc", "top_k": 2,
                "answer_type": "list"}) == ["Cà phê", "Trà"]


def test_grouped_number_takes_value_column(run):
    assert run({"source": "sales", "measure": SUM, "group_by": ["Món"], "order": "asc", "top_k": 1,
                "answer_type": "number"}) == 20000


def test_relative_previous_month(run):
    assert run({"source": "sales", "measure": SUM, "answer_type": "number",
                "time": {"column": "Ngày", "relative": {"unit": "month", "offset": -1}}}) == 85000


def test_absolute_window_end_exclusive(run):
    assert run({"source": "sales", "measure": SUM, "answer_type": "number",
                "time": {"column": "Ngày", "start": "2026-03-01", "end": "2026-03-05"}}) == 65000


def test_time_bucket_best_month(run):
    assert run({"source": "sales", "measure": SUM, "time_bucket": ["Ngày", "month"], "order": "desc",
                "top_k": 1, "answer_type": "name"}) == "2026-04"


def test_compare_pct(run):
    v = run({"source": "sales", "measure": SUM, "answer_type": "percent",
             "time": {"column": "Ngày", "relative": {"unit": "month", "offset": 0}},
             "compare": {"base": {"column": "Ngày", "relative": {"unit": "month", "offset": -1}}, "output": "pct"}})
    assert v == pytest.approx(5.88, abs=0.01)


def test_compare_diff(run):
    assert run({"source": "sales", "measure": SUM, "answer_type": "number",
                "time": {"column": "Ngày", "start": "2026-04-01", "end": "2026-05-01"},
                "compare": {"base": {"column": "Ngày", "start": "2026-03-01", "end": "2026-04-01"},
                            "output": "diff"}}) == 5000


def test_ratio_percent(run):
    assert run({"source": "sales", "answer_type": "percent",
                "measure": {"agg": "ratio",
                            "numerator": {"agg": "sum", "column": "Thành tiền",
                                          "filters": [{"column": "Món", "op": "eq", "value": "Cà phê"}]},
                            "denominator": SUM}}) == 40.0


def test_yes_no(run):
    plan = {"source": "sales", "measure": {"agg": "count"}, "answer_type": "yes_no",
            "filters": [{"column": "Thành tiền", "op": "range", "low": 34000}]}
    assert run(plan) is True
    plan["filters"][0]["low"] = 99999
    assert run(plan) is False


def test_contains_is_accent_insensitive(run):
    assert run({"source": "sales", "measure": {"agg": "count"}, "answer_type": "number",
                "filters": [{"column": "Món", "op": "contains", "value": "ca phe"}]}) == 2


def test_in_and_is_null(run):
    assert run({"source": "sales", "measure": {"agg": "count"}, "answer_type": "number",
                "filters": [{"column": "Món", "op": "in", "values": ["Trà", "Sữa"]}]}) == 3
    assert run({"source": "sales", "measure": {"agg": "count"}, "answer_type": "number",
                "filters": [{"column": "Món", "op": "is_null"}]}) == 0


def test_join_on_detected_key(run):
    assert run({"source": "sales", "join": {"table": "orders", "left_on": "Mã đơn", "right_on": "Mã đơn"},
                "measure": SUM, "answer_type": "number",
                "filters": [{"column": "Khách", "op": "eq", "value": "Lan"}]}) == 100000


def test_join_not_on_key_rejected(profile):
    qp = QueryPlan.model_validate({"source": "sales", "join": {"table": "orders", "left_on": "Món", "right_on": "Khách"},
                                   "measure": SUM, "answer_type": "number"})
    with pytest.raises(PlanNotApplicable, match="join"):
        compile_plan(qp, profile)


def test_unknown_column_gives_hints(profile):
    qp = QueryPlan.model_validate({"source": "sales", "measure": {"agg": "sum", "column": "Thanh tien"},
                                   "answer_type": "number"})
    with pytest.raises(PlanNotApplicable) as e:
        compile_plan(qp, profile)
    assert "Thành tiền" in e.value.hints


def test_sum_of_text_column_rejected(profile):
    qp = QueryPlan.model_validate({"source": "sales", "measure": {"agg": "sum", "column": "Món"},
                                   "answer_type": "number"})
    with pytest.raises(PlanNotApplicable, match="number"):
        compile_plan(qp, profile)


def test_unsupported_plan(profile):
    qp = QueryPlan.model_validate({"source": "sales", "measure": {"agg": "count"}, "answer_type": "number",
                                   "unsupported": "needs a median"})
    with pytest.raises(PlanNotApplicable, match="median"):
        compile_plan(qp, profile)


def test_awkward_column_names_are_quoted():
    df = pd.DataFrame({"order": ["a", "b", "a"], "Thành tiền": [1.0, 2.0, 3.0], 'a"b': [1.0, 1.0, 1.0],
                       "select": ["x", "y", "x"]})
    prof = build_profile({"weird table": df})
    store = Store.from_frames({"weird table": df})
    qp = QueryPlan.model_validate({"source": "weird table", "measure": {"agg": "sum", "column": 'a"b'},
                                   "group_by": ["order"], "order": "desc", "top_k": 1, "answer_type": "number",
                                   "filters": [{"column": "select", "op": "eq", "value": "x"}]})
    cq = compile_plan(qp, prof)
    assert extract_value(store.run(cq.sql, cq.params), qp) == 2.0


def test_empty_result_is_none(run):
    assert run({"source": "sales", "measure": SUM, "group_by": ["Món"], "order": "desc", "top_k": 1,
                "answer_type": "name", "filters": [{"column": "Món", "op": "eq", "value": "nope"}]}) is None


def test_grouped_date_answer_returns_the_key(run):
    assert run({"source": "sales", "measure": SUM, "time_bucket": ["Ngày", "day"], "order": "desc", "top_k": 1,
                "answer_type": "date"}) == "2026-03-01"
    v = run({"source": "sales", "measure": SUM, "group_by": ["Ngày"], "order": "desc", "top_k": 1,
             "answer_type": "date"})
    assert str(v)[:10] == "2026-03-01"


def test_date_range_ending_on_a_month_start_excludes_that_day(run):
    # models write a calendar month as 2026-02-01 .. 2026-03-01, meaning "up to March"
    assert run({"source": "sales", "measure": SUM, "answer_type": "number",
                "filters": [{"column": "Ngày", "op": "range", "low": "2026-02-01", "high": "2026-03-01"}]}) in (None, 0)


def test_date_range_ending_mid_month_includes_that_day(run):
    assert run({"source": "sales", "measure": SUM, "answer_type": "number",
                "filters": [{"column": "Ngày", "op": "range", "low": "2026-03-01", "high": "2026-03-05"}]}) == 85000


def test_date_range_with_a_datetime_low_and_date_high(profile, store):
    from datetime import datetime
    qp = QueryPlan.model_validate({"source": "sales", "measure": SUM, "answer_type": "number", "filters": [
        {"column": "Ngày", "op": "range", "low": datetime(2026, 3, 1, 0, 0), "high": "2026-04-01"}]})
    cq = compile_plan(qp, profile)
    assert extract_value(store.run(cq.sql, cq.params), qp) == 85000
