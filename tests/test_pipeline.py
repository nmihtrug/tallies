import json

import pandas as pd
import pytest

from tallies.decide import MockDecider
from tallies.decide.base import Decision
from tallies.llm.client import LLMError, MockLLM
from tallies.pipeline import ROUTES, Agent
from tallies.reliability import AbstainPolicy, read_log, replay

FRAME = pd.DataFrame({
    "Ngày": pd.to_datetime(["2026-03-01", "2026-03-05", "2026-04-02", "2026-04-10"]),
    "Món": ["Cà phê", "Trà", "Cà phê", "Sữa"],
    "Thành tiền": [35000.0, 30000.0, 35000.0, 25000.0],
})
PLAN_SUM = {"source": "sales", "measure": {"agg": "sum", "column": "Thành tiền"}, "answer_type": "number",
            "filters": [{"column": "Món", "op": "eq", "value": "ca phe"}]}
PLAN_BAD = {"source": "sales", "measure": {"agg": "sum", "column": "Doanh số"}, "answer_type": "number"}
SQL_OK = '```sql\nSELECT sum("Thành tiền") FROM "sales" WHERE "Món" = \'Cà phê\'\n```'
SQL_OTHER = '```sql\nSELECT sum("Thành tiền") FROM "sales"\n```'


def script(plan_fast, plan_think=None, sqls=()):
    sqls = list(sqls)

    def run(messages, thinking):
        system = messages[0]["content"]
        if "JSON query plan" in system:
            p = plan_think if (thinking and plan_think is not None) else plan_fast
            return p if isinstance(p, str) else json.dumps(p)
        if "DuckDB SQL" in system:
            return sqls.pop(0) if sqls else "no idea"
        raise AssertionError("unexpected prompt")
    return MockLLM(run)


def decider(p_answerable=0.9, route="answer", judge_pick=0):
    def rule(kind, state, q, opts):
        if kind == "yes_no":
            return Decision("yes" if p_answerable >= 0.5 else "no", p_answerable,
                            {"yes": p_answerable, "no": 1 - p_answerable}, True)
        if opts == ROUTES:
            return Decision(route, 0.9, {route: 0.9}, True)
        if "Which candidate" in q:
            return Decision(opts[judge_pick], 0.8, {o: 0.1 for o in opts} | {opts[judge_pick]: 0.8}, True)
        return Decision(opts[0], 0.9, {opts[0]: 0.9}, True)
    return MockDecider(rule)


def session(llm, dec, tmp_path=None, **kw):
    agent = Agent(llm=llm, decider=dec, log_path=(tmp_path / "log.jsonl") if tmp_path else None, **kw)
    return agent.load_frames({"sales": FRAME})


def test_fast_valid_plan(tmp_path):
    a = session(script(PLAN_SUM), decider(), tmp_path).ask("Doanh thu cà phê?")
    assert not a.abstained and a.value == 70000
    assert a.evidence and "sum" in a.evidence.sql.lower() and a.evidence.rows
    assert [s.name for s in a.steps] == ["answerable", "route", "plan", "final"]


def test_fast_bad_plan_uses_sql_fallback():
    llm = script(PLAN_BAD, sqls=[SQL_OK])
    a = session(llm, decider()).ask("Doanh thu cà phê?")
    assert a.value == 70000 and not a.abstained
    hint = [c for c in llm.calls if "DuckDB SQL" in c["messages"][0]["content"]][0]["messages"][-1]["content"]
    assert "Doanh số" in hint


def test_full_consensus_makes_no_sql_calls():
    llm = script(PLAN_SUM, PLAN_SUM)
    a = session(llm, decider()).ask("Doanh thu cà phê?", mode="full")
    assert a.value == 70000 and len(llm.calls) == 2
    assert a.steps[-1].detail["path"] == "consensus"


def test_full_disagreement_split_goes_to_judge():
    plan_think = dict(PLAN_SUM, filters=[])  # 125000
    llm = script(PLAN_SUM, plan_think, sqls=[SQL_OK, SQL_OTHER, "no idea"])
    dec = decider(judge_pick=0)
    a = session(llm, dec).ask("Doanh thu cà phê?", mode="full")
    assert any("Which candidate" in c[1] for c in dec.calls)
    assert not a.abstained and a.steps[-1].detail["path"] in ("judge", "vote")


def test_not_answerable_abstains():
    llm = script(PLAN_SUM)
    a = session(llm, decider(p_answerable=0.1)).ask("Bao nhiêu khách nữ?")
    assert a.abstained and a.reason == "not_answerable" and llm.calls == []


def test_clarify_route_abstains():
    a = session(script(PLAN_SUM), decider(route="clarify")).ask("Cái nào tốt nhất?")
    assert a.abstained and a.reason == "needs_clarification"


def test_llm_down_abstains_with_llm_error():
    llm = MockLLM(lambda m, t: LLMError("connection refused"))
    a = session(llm, decider()).ask("Doanh thu cà phê?", mode="full")
    assert a.abstained and a.reason == "llm_error"


def test_prose_without_json_or_sql_is_no_valid_query():
    a = session(script("I am not sure.", sqls=["Sorry."]), decider()).ask("Doanh thu?")
    assert a.abstained and a.reason == "no_valid_query"


def test_unknown_value_with_none_of_these_goes_to_sql():
    plan = dict(PLAN_SUM, filters=[{"column": "Món", "op": "eq", "value": "bia"}])

    def rule(kind, state, q, opts):
        if kind == "yes_no":
            return Decision("yes", 0.9, {"yes": 0.9}, True)
        if opts == ROUTES:
            return Decision("answer", 0.9, {}, True)
        return Decision("none of these", 0.9, {}, True)
    llm = script(plan, sqls=[SQL_OK])
    a = session(llm, MockDecider(rule)).ask("Doanh thu bia?")
    assert a.value == 70000


def test_log_record_replays_to_same_decision(tmp_path):
    s = session(script(PLAN_SUM), decider(), tmp_path)
    a = s.ask("Doanh thu cà phê?")
    [rec] = read_log(tmp_path / "log.jsonl")
    assert {"id", "question", "mode", "calls", "gates", "candidates", "answer_type", "final"} <= set(rec)
    assert replay([rec], AbstainPolicy())[0]["final"]["abstained"] is a.abstained is False


def test_decider_error_on_answerable_gate_is_skipped():
    def rule(kind, state, q, opts):
        if kind == "yes_no":
            raise LLMError("decider down")
        return Decision(opts[0], 0.9, {}, True)
    a = session(script(PLAN_SUM), MockDecider(rule)).ask("Doanh thu cà phê?")
    assert a.value == 70000


def test_module_level_ask_with_dataframe(monkeypatch):
    import tallies

    monkeypatch.setattr("tallies.pipeline._default_clients",
                        lambda settings: (script(dict(PLAN_SUM, source="data")), decider()))
    a = tallies.ask(FRAME, "Doanh thu cà phê?")
    assert a.value == 70000


def test_route_gate_offers_answer_or_clarify_only():
    dec = decider()
    session(script(PLAN_SUM), dec).ask("Doanh thu cà phê?")
    route_opts = [c[2] for c in dec.calls if c[0] == "choose"]
    assert route_opts[0] == ["answer", "clarify"]


def test_sql_label_and_value_row_is_a_name_answer():
    sql = '```sql\nSELECT "Món", sum("Thành tiền") AS t FROM "sales" GROUP BY 1 ORDER BY t DESC LIMIT 1\n```'
    a = session(script("no plan here", sqls=[sql]), decider()).ask("Món nào bán nhiều tiền nhất?")
    assert a.value == "Cà phê" and a.answer_type == "name"


def test_sql_uses_answer_type_of_a_failed_plan():
    plan = dict(PLAN_BAD, answer_type="name", group_by=["Món"])
    sql = '```sql\nSELECT "Món" FROM "sales" GROUP BY 1 ORDER BY count(*) DESC LIMIT 1\n```'
    a = session(script(plan, sqls=[sql]), decider()).ask("Món nào bán nhiều nhất?")
    assert a.value == "Cà phê" and a.answer_type == "name"


def test_log_keeps_attempt_errors(tmp_path):
    s = session(script(PLAN_BAD, sqls=[SQL_OK]), decider(), tmp_path)
    s.ask("Doanh thu cà phê?")
    [rec] = read_log(tmp_path / "log.jsonl")
    att = {a["source"]: a for a in rec["attempts"]}
    assert "Doanh số" in att["plan_fast"]["error"] and att["sql_0"]["error"] is None and att["sql_0"]["value"] == 70000


def test_answerable_gate_asks_plainly_without_criteria():
    seen = []

    class Rec(MockDecider):
        def yes_no(self, state, question, criteria=None):
            seen.append((question, criteria))
            return super().yes_no(state, question, criteria)
    base = decider()
    session(script(PLAN_SUM), Rec(base.rule)).ask("Tổng doanh thu cà phê?")
    q, criteria = seen[0]
    assert q.startswith("Can this question be answered using only these tables?") and criteria is None


def test_route_goes_to_the_route_decider_when_one_is_set():
    dec = decider(route="clarify")
    dec.route_decider = decider(route="answer")
    a = session(script(PLAN_SUM), dec).ask("Tổng doanh thu cà phê?")
    assert not a.abstained and a.value == 70000
