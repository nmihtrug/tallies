"""Decide the final answer from logged gates and candidates. Used live and for offline replay."""

from __future__ import annotations

from typing import Any

from tallies.reliability.normalize import normalize_value
from tallies.reliability.policy import AbstainPolicy
from tallies.reliability.vote import Candidate, vote


SKIPPED_GATE_P = 0.5


def _gate(record: dict, name: str) -> dict | None:
    hits = [g for g in record.get("gates", []) if g.get("gate") == name and g.get("p") is not None]
    return hits[-1] if hits else None


def _abstain(reason: str, path: str) -> dict:
    return {"value": None, "abstained": True, "reason": reason, "confidence": 0.0, "path": path}


def finalize(record: dict, policy: AbstainPolicy) -> dict:
    """Return record['final'] recomputed from record['gates'] and record['candidates'].

    Record keys used: answer_type, gates[{gate, p, decision, value?}], candidates[{value, source, weight}],
    final.path ('consensus' keeps the consensus candidate), final.reason (kept when there is no candidate).
    """
    prev = record.get("final") or {}
    ans = _gate(record, "answerable")
    skipped = ans is None and any(g.get("gate") == "answerable" for g in record.get("gates", []))
    # A gate that failed is not a pass: the answer goes ahead, but with capped confidence and a mark.
    p_ans = SKIPPED_GATE_P if skipped else (1.0 if ans is None else float(ans["p"]))
    out = _finalize(record, policy, prev, ans, p_ans)
    if skipped:
        out["gate_skipped"] = True
    return out


def _finalize(record: dict, policy: AbstainPolicy, prev: dict, ans: dict | None, p_ans: float) -> dict:
    if ans is not None and not policy.allows("answerable", p_ans):
        return _abstain("not_answerable", "gate")
    route = _gate(record, "route")
    if route is not None and route.get("decision") == "clarify":
        return _abstain("needs_clarification", "gate")
    atype = record.get("answer_type", "number")
    cands = [Candidate(c["value"], c["source"], float(c.get("weight", 1.0))) for c in record.get("candidates", [])]
    if prev.get("path") == "consensus" and cands:
        return {"value": cands[0].value, "abstained": False, "reason": None,
                "confidence": round(p_ans, 4), "path": "consensus"}
    res = vote(cands, atype, policy.threshold("vote_share"))
    if res.winner is None:
        return _abstain(prev.get("reason") or "no_valid_query", "vote")
    if not res.split:
        return {"value": res.winner.value, "abstained": False, "reason": None,
                "confidence": round(p_ans * res.share, 4), "path": "vote"}
    judge = _gate(record, "judge")
    if judge is None or not policy.allows("judge", float(judge["p"])):
        return _abstain("low_confidence", "judge")
    chosen: Any = judge.get("value")
    key = normalize_value(chosen, atype)
    match = next((g for g in res.groups if g.key == key), None)
    if match is None:
        return _abstain("low_confidence", "judge")
    return {"value": match.members[0].value, "abstained": False, "reason": None,
            "confidence": round(p_ans * float(judge["p"]), 4), "path": "judge"}


def replay(records: list[dict], policy: AbstainPolicy) -> list[dict]:
    """Recompute every record's final decision under `policy` without calling any model."""
    return [{**r, "final": finalize(r, policy)} for r in records]
