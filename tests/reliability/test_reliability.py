import json
import subprocess
import sys

import pytest

from tallies.reliability import (AbstainPolicy, Candidate, RunLog, cascade, normalize_value, read_log,
                                   replay, vote)


def test_normalize_value():
    assert normalize_value(10.004, "number") == normalize_value(10.0, "number")
    assert normalize_value("Cà Phê ", "name") == normalize_value("ca phe", "name")
    assert normalize_value(["B", "a"], "list") == normalize_value(["A", "b"], "list")
    assert normalize_value(["a", "b"], "list", ordered=True) != normalize_value(["b", "a"], "list", ordered=True)
    assert normalize_value(None, "number") is None
    assert normalize_value(True, "yes_no") == normalize_value(True, "yes_no")


def test_vote_weighted_winner():
    r = vote([Candidate(10.0, "plan_think", 1.5), Candidate(10.004, "sql_0"), Candidate(12, "sql_1")], "number")
    assert r.winner.value == 10.0 and r.share == pytest.approx(2.5 / 3.5) and not r.split
    assert len(r.groups) == 2 and r.groups[0].weight == 2.5


def test_vote_tie_is_split():
    r = vote([Candidate(1, "a"), Candidate(2, "b")], "number")
    assert r.split


def test_vote_ignores_none_and_handles_empty():
    r = vote([Candidate(None, "a"), Candidate(None, "b")], "number")
    assert r.winner is None and r.groups == [] and r.share == 0.0


def test_vote_folds_names():
    r = vote([Candidate("Cà phê", "a"), Candidate("ca phe", "b"), Candidate("Trà", "c")], "name")
    assert r.share == pytest.approx(2 / 3) and r.winner.value == "Cà phê"


def test_cascade_consensus_skips_fallback():
    calls = []
    r = cascade(lambda: 5, lambda: 5, lambda a, b: calls.append(1) or 7, agree=lambda a, b: a == b)
    assert r.path == "consensus" and r.value == 5 and not calls


def test_cascade_fallback():
    r = cascade(lambda: 5, lambda: 6, lambda a, b: a + b, agree=lambda a, b: a == b)
    assert r.path == "fallback" and r.value == 11 and (r.fast, r.slow) == (5, 6)


def test_policy():
    p = AbstainPolicy()
    assert p.allows("answerable", 0.3) and not p.allows("answerable", 0.2)
    assert AbstainPolicy({"answerable": 0.6}).allows("judge", 0.55)


def _record(p_answerable):
    return {"id": "q1", "question": "q", "mode": "fast", "calls": [],
            "gates": [{"gate": "answerable", "p": p_answerable, "decision": "yes"}],
            "candidates": [{"value": 3.0, "source": "plan_fast", "weight": 1.0}],
            "answer_type": "number",
            "final": {"value": 3.0, "abstained": False, "reason": None, "confidence": p_answerable, "path": "vote"}}


def test_runlog_roundtrip(tmp_path):
    log = RunLog(tmp_path / "log.jsonl")
    log.write(_record(0.55))
    log.write(_record(0.9))
    recs = read_log(tmp_path / "log.jsonl")
    assert [r["gates"][0]["p"] for r in recs] == [0.55, 0.9]


def test_replay_stricter_policy_turns_answer_into_abstain():
    out = replay([_record(0.55), _record(0.9)], AbstainPolicy({"answerable": 0.6}))
    assert out[0]["final"]["abstained"] is True and out[0]["final"]["reason"] == "not_answerable"
    assert out[1]["final"]["abstained"] is False and out[1]["final"]["value"] == 3.0


def test_replay_same_policy_reproduces():
    rec = _record(0.55)
    assert replay([rec], AbstainPolicy())[0]["final"]["abstained"] is False


def test_reliability_imports_nothing_else_from_tallies():
    code = ("import sys, tallies.reliability; "
            "bad=[m for m in sys.modules if m.startswith('tallies.') and not m.startswith('tallies.reliability')]; "
            "print(bad); assert not bad")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def test_errored_gates_are_ignored():
    rec = _record(0.9)
    rec["gates"] = [{"gate": "answerable", "p": None, "decision": None, "error": "down"}]
    assert replay([rec], AbstainPolicy())[0]["final"]["abstained"] is False
