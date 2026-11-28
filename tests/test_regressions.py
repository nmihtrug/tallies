"""Regression tests: inputs that once produced wrong answers or uncaught errors."""
import json
from datetime import time

import httpx
import pandas as pd
import pytest

from tallies.decide import LLMDecider, MockDecider, StrandsDecider
from tallies.decide.base import Decision
from tallies.llm.client import LLMError, MockLLM, OpenAICompatClient
from tallies.config import Settings
from tallies.load.clean import clean_table
from tallies.load.read import RawTable
from tallies.load.variants import cluster_variants
from tallies.pipeline import Agent
from tallies.plan.compile import PlanNotApplicable, compile_plan, extract_value
from tallies.plan.normalize import normalize_plan
from tallies.plan.schema import QueryPlan
from tallies.profile import build_profile
from tallies.store import Store


# 1. forward-fill only real id columns
def test_order_total_is_not_forward_filled():
    raw = RawTable("t", "S", [["Order ID", "Item", "Qty", "Order Total"],
                              ["A1", "x", 1, 20], [None, "y", 1, None], ["A2", "z", 1, 20], [None, "w", 1, None]])
    df, rep = clean_table(raw)
    assert df["Order Total"].sum() == 40
    assert [a.column for a in rep.actions if a.kind == "ffill"] == ["Order ID"]


def test_discount_code_is_not_forward_filled():
    raw = RawTable("t", "S", [["Ngày", "Món", "Mã giảm giá", "Thành tiền"],
                              ["01/03/2026", "a", "SALE10", 10], ["02/03/2026", "b", None, 20],
                              ["03/03/2026", "c", None, 30]])
    df, _ = clean_table(raw)
    assert df["Mã giảm giá"].tolist() == ["SALE10", None, None]


# 2. accent-only differences never merge
@pytest.mark.parametrize("vals", [["Trần Văn Hùng", "Trần Văn Hưng", "Trần Văn Hùng"], ["Bánh bò", "Bánh bơ", "Bánh bò"]])
def test_accent_only_differences_do_not_merge(vals):
    assert cluster_variants(vals) == {}


def test_unaccented_spelling_still_merges():
    assert cluster_variants(["Trần Văn Hùng", "Trần Văn Hùng", "tran van hung"]) == {"tran van hung": "Trần Văn Hùng"}


# 3. join keys only on id columns
def test_join_keys_require_id_columns():
    staff = pd.DataFrame({"Hours": [1.0, 2.0], "Staff ID": ["S1", "S2"], "Team": ["A", "B"]})
    shifts = pd.DataFrame({"Hours": [1.0, 2.0, 4.0], "Staff ID": ["S1", "S2", "S1"]})
    p = build_profile({"staff": staff, "shifts": shifts})
    assert [k for k in p.join_keys if "Hours" in k] == []
    assert ("staff", "Staff ID", "shifts", "Staff ID") in p.join_keys


# 4. accent-insensitive eq on text columns without a value list
def test_eq_on_free_text_column_folds_accents():
    names = [f"Khách {i}" for i in range(300)] + ["Nguyễn Văn An"] * 3
    df = pd.DataFrame({"Khách": names, "Tiền": [1.0] * len(names)})
    prof, store = build_profile({"t": df}), Store.from_frames({"t": df})
    qp = QueryPlan.model_validate({"source": "t", "measure": {"agg": "count"}, "answer_type": "number",
                                   "filters": [{"column": "Khách", "op": "eq", "value": "nguyen van an"}]})
    cq = compile_plan(qp, prof)
    assert extract_value(store.run(cq.sql, cq.params), qp) == 3


# 5. no exception escapes
FRAME = pd.DataFrame({"Ngày": pd.to_datetime(["2026-03-01", "2026-04-02"]), "Món": ["Cà phê", "Trà"],
                      "Thành tiền": [35000.0, 30000.0]})


def _ok_decider():
    return MockDecider(lambda kind, s, q, o: Decision("yes" if kind == "yes_no" else o[0], 0.9, {}, True))


@pytest.mark.parametrize("plan", [
    {"source": "sales", "join": {"on": "x"}, "measure": {"agg": "count"}, "answer_type": "number"},
    {"source": "sales", "measure": {"agg": "max", "column": "Món"}, "answer_type": "percent"},
    {"source": "sales", "measure": {"agg": "max", "column": "Ngày"}, "answer_type": "percent"},
])
def test_bad_plans_do_not_raise(plan):
    llm = MockLLM(lambda m, t: json.dumps(plan) if "JSON query plan" in m[0]["content"] else "no sql")
    a = Agent(llm=llm, decider=_ok_decider()).load_frames({"sales": FRAME}).ask("q?")
    assert a.abstained or a.value is not None


@pytest.mark.parametrize("body", [[1, 2], "x", {"choices": [{"message": None}]},
                                  {"choices": [{"message": {"content": [{"type": "text"}]}}]},
                                  {"choices": [{"message": {"content": "A"},
                                                "logprobs": {"content": [{"top_logprobs": [{"token": "A", "logprob": None}]}]}}]}])
def test_malformed_server_bodies_raise_llmerror(body):
    c = OpenAICompatClient(Settings(base_url="http://x/v1", thinking_style="none"),
                           transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)))
    with pytest.raises(LLMError):
        c.chat([], thinking=False, logprobs=5)


@pytest.mark.parametrize("answer,call", [({"type": "noul"}, "yes_no"), ({"type": "choice"}, "choose"),
                                         ({"type": "score", "probabilities": {"7": 1.0}}, "score")])
def test_malformed_decider_answers_raise_llmerror(answer, call):
    d = StrandsDecider("http://d", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"answers": {"q": answer}})))
    with pytest.raises(LLMError):
        if call == "yes_no":
            d.yes_no("s", "q")
        elif call == "choose":
            d.choose("s", "q", ["a", "b"])
        else:
            d.score("s", "q", ["lo", "hi"])


def test_unexpected_internal_error_becomes_abstention(monkeypatch):
    sess = Agent(llm=MockLLM([]), decider=_ok_decider()).load_frames({"sales": FRAME})
    monkeypatch.setattr(sess, "_plan", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    a = sess.ask("q?")
    assert a.abstained and a.reason == "internal_error"


# 6. a skipped gate does not report full confidence
def test_skipped_answerable_gate_caps_confidence_and_marks_answer():
    plan = {"source": "sales", "measure": {"agg": "sum", "column": "Thành tiền"}, "answer_type": "number"}

    def rule(kind, s, q, o):
        raise LLMError("decider down")
    llm = MockLLM(lambda m, t: json.dumps(plan))
    a = Agent(llm=llm, decider=MockDecider(rule)).load_frames({"sales": FRAME}).ask("q?")
    assert a.value == 65000 and a.confidence <= 0.5
    assert a.steps[-1].detail["uncalibrated"] is True and a.steps[-1].detail["gate_skipped"] is True


# 7. an unparseable decider reply is an error, not a "no"; plain "Yes" is understood
def test_llm_decider_unparseable_reply_raises():
    with pytest.raises(LLMError):
        LLMDecider(MockLLM(["maybe later"])).choose("s", "q", ["alpha", "beta"])


@pytest.mark.parametrize("reply,expected", [("Yes", "yes"), ("**A**", "yes"), ("no.", "no")])
def test_llm_decider_reads_words_and_decorated_letters(reply, expected):
    assert LLMDecider(MockLLM([reply])).yes_no("s", "q").choice == expected


# 8. an empty time window is not silently widened
def test_empty_time_window_is_not_applicable():
    prof = build_profile({"sales": FRAME})
    with pytest.raises(PlanNotApplicable, match="time"):
        normalize_plan({"source": "sales", "measure": {"agg": "sum", "column": "Thành tiền"},
                        "answer_type": "number", "time": {"column": "Ngày"}}, prof)


# 9. time of day stored as a fraction of a day
def test_time_of_day_fractions_are_coerced():
    raw = RawTable("t", "S", [["Giờ", "Món"], [0.375, "a"], [0.5, "b"], [time(14, 30), "c"]])
    df, rep = clean_table(raw)
    assert df["Giờ"].tolist() == ["09:00", "12:00", "14:30"]
    assert any(a.kind == "coerce" and a.column == "Giờ" for a in rep.actions)


# re-graded minor: date `in` filter must match whole days
def test_date_in_filter_matches_whole_days():
    df = pd.DataFrame({"Ngày": pd.to_datetime(["2026-03-01 09:30", "2026-03-01", "2026-03-02"], format="ISO8601"), "x": [1.0, 1.0, 1.0]})
    prof, store = build_profile({"t": df}), Store.from_frames({"t": df})
    qp = QueryPlan.model_validate({"source": "t", "measure": {"agg": "count"}, "answer_type": "number",
                                   "filters": [{"column": "Ngày", "op": "in", "values": ["2026-03-01", "2026-03-02"]}]})
    cq = compile_plan(qp, prof)
    assert extract_value(store.run(cq.sql, cq.params), qp) == 3


# re-graded minor: the architecture doc describes the current route gate
def test_architecture_doc_matches_routes():
    from pathlib import Path

    from tallies.pipeline import ROUTES
    text = (Path(__file__).resolve().parents[1] / "docs" / "architecture.md").read_text(encoding="utf-8")
    assert "plan / sql / clarify" not in text and all(r in text for r in ROUTES)
