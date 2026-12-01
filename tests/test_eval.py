import json

import pandas as pd

from tallies.decide import MockDecider
from tallies.decide.base import Decision
from tallies.eval import run_eval
from tallies.llm.client import MockLLM
from tallies.pipeline import Agent
from tallies.reliability import read_log


def _dataset(tmp_path):
    d = tmp_path / "tiny"
    d.mkdir()
    pd.DataFrame({"Item": ["a", "b", "a"], "Amount": [1, 2, 3]}).to_csv(d / "data.csv", index=False)
    qs = [
        {"id": "t1", "question": "total of a?", "answer_type": "number", "answer": 4.0, "answerable": True},
        {"id": "t2", "question": "total of b?", "answer_type": "number", "answer": 2.0, "answerable": True},
        {"id": "t3", "question": "how many women?", "answer_type": "number", "answer": None, "answerable": False},
        {"id": "t4", "question": "what is unknown?", "answer_type": "number", "answer": 9.0, "answerable": True},
        {"id": "t5", "question": "any colour?", "answer_type": "name", "answer": None, "answerable": False},
    ]
    (d / "questions.jsonl").write_text("\n".join(json.dumps(q) for q in qs) + "\n", encoding="utf-8")
    return d


PLANS = {
    "total of a?": {"source": "data", "measure": {"agg": "sum", "column": "Amount"}, "answer_type": "number",
                    "filters": [{"column": "Item", "op": "eq", "value": "a"}]},
    "total of b?": {"source": "data", "measure": {"agg": "sum", "column": "Amount"}, "answer_type": "number"},
    "any colour?": {"source": "data", "measure": {"agg": "count"}, "answer_type": "number"},
}


def _agent(tmp_path=None):
    def llm(messages, thinking):
        user = messages[-1]["content"]
        for q, plan in PLANS.items():
            if q in user:
                return json.dumps(plan)
        return "no plan"

    def rule(kind, state, q, opts):
        if kind == "yes_no":
            p = 0.05 if ("women" in q or "unknown" in q) else 0.9
            return Decision("yes" if p > 0.5 else "no", p, {}, True)
        return Decision(opts[0], 0.9, {}, True)
    return Agent(llm=MockLLM(llm), decider=MockDecider(rule))


def test_run_eval_counts_and_score(tmp_path):
    rep = run_eval(_dataset(tmp_path), _agent(), log_path=tmp_path / "log.jsonl")
    by_id = {r["id"]: r["outcome"] for r in rep.per_question}
    assert by_id == {"t1": "right", "t2": "wrong", "t3": "right", "t4": "abstain", "t5": "wrong"}
    assert (rep.n, rep.right, rep.wrong, rep.abstained) == (5, 2, 2, 1)
    assert rep.score == 0.0
    assert [r["id"] for r in read_log(tmp_path / "log.jsonl")] == ["t1", "t2", "t3", "t4", "t5"]


def test_run_eval_limit(tmp_path):
    rep = run_eval(_dataset(tmp_path), _agent(), limit=2)
    assert rep.n == 2


def test_one_item_list_matches_a_single_name():
    from tallies.eval import outcome
    gold = {"answerable": True, "answer_type": "name", "answer": "Trần Thị Bình"}
    assert outcome(gold, False, ["Trần Thị Bình"]) == "right"
    assert outcome(gold, False, ["Trần Thị Bình", "Lan"]) == "wrong"
