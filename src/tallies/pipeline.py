"""The ask pipeline: gates -> query plan(s) -> SQL fallback -> vote -> judge -> answer or abstain."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from tallies.config import Settings
from tallies.decide import Decider, make_decider
from tallies.llm.client import LLMClient, LLMError, LLMResponse, OpenAICompatClient
from tallies.llm.parse import ParseError, extract_json, extract_sql
from tallies.llm.prompts import plan_messages, sql_messages
from tallies.load.clean import NoTableError, clean_table
from tallies.load.read import read_file
from tallies.load.report import CleaningReport
from tallies.plan.compile import PlanNotApplicable, compile_plan, extract_value
from tallies.plan.normalize import normalize_plan, resolve_value
from tallies.plan.schema import OPS, Filter, Measure, QueryPlan
from tallies.profile import Profile, build_profile, render_profile
from tallies.reliability import AbstainPolicy, Candidate, RunLog, cascade, finalize, normalize_value, vote
from tallies.store import QueryResult, SQLError, Store
from tallies.types import Answer, Evidence, Step

ROUTES = ["answer", "clarify"]
NONE_OF_THESE = "none of these"
# Asked plainly and without yes/no criteria: on the example questions Strands Decider separated answerable
# from unanswerable questions best this way (docs/decision-model.md).
ANSWERABLE_QUESTION = "Can this question be answered using only these tables? Question: {question}"
SQL_SAMPLE_TEMPERATURE = 0.7
JUDGE_TOP = 3
LOG_TEXT_CHARS = 4000


@dataclass
class _Attempt:
    source: str
    value: Any = None
    answer_type: str | None = None
    evidence: Evidence | None = None
    error: str | None = None


def _default_clients(settings: Settings) -> tuple[LLMClient, Decider]:
    llm = OpenAICompatClient(settings)
    return llm, make_decider(settings, llm)


class Agent:
    def __init__(self, settings: Settings | None = None, llm: LLMClient | None = None,
                 decider: Decider | None = None, log_path: str | Path | None = None):
        self.settings = settings or Settings.from_env()
        if llm is None or decider is None:
            d_llm, d_dec = _default_clients(self.settings)
            llm = llm or d_llm
            decider = decider or d_dec
        self.llm, self.decider = llm, decider
        self.policy = AbstainPolicy(dict(self.settings.thresholds))
        self.log = RunLog(log_path) if log_path else None

    def load(self, path: str | Path) -> "Session":
        tables, reports, errors = {}, [], []
        for raw in read_file(path):
            try:
                df, rep = clean_table(raw)
            except NoTableError as e:
                errors.append(e)
                continue
            tables[raw.name] = df
            reports.append(rep)
        if not tables:
            raise errors[0] if errors else NoTableError(str(path), "the file has no sheets")
        return Session(self, tables, reports)

    def load_frames(self, tables: dict[str, pd.DataFrame]) -> "Session":
        return Session(self, dict(tables), [])


class Session:
    def __init__(self, agent: Agent, tables: dict[str, pd.DataFrame], reports: list[CleaningReport]):
        self.agent = agent
        self.tables = tables
        self.reports = reports
        self.profile: Profile = build_profile(tables)
        self.store = Store.from_frames(tables)
        self.profile_text = render_profile(self.profile)

    # ---- model and decider calls, all recorded ----
    def _llm(self, rec: dict, kind: str, messages: list[dict], thinking: bool, **kw) -> LLMResponse | None:
        try:
            r = self.agent.llm.chat(messages, thinking=thinking, **kw)
        except LLMError as e:
            rec["calls"].append({"kind": kind, "thinking": thinking, "elapsed_ms": None, "error": str(e)[:300],
                                 "text": None})
            return None
        rec["calls"].append({"kind": kind, "thinking": thinking, "elapsed_ms": r.elapsed_ms, "error": None,
                             "text": r.text[:LOG_TEXT_CHARS], "reasoning": (r.reasoning or "")[:LOG_TEXT_CHARS]})
        return r

    def _gate(self, rec: dict, gate: str, fn, *args, **kw):
        try:
            d = fn(*args, **kw)
        except LLMError as e:
            rec["gates"].append({"gate": gate, "p": None, "decision": None, "error": str(e)[:300]})
            return None
        entry = {"gate": gate, "p": round(float(d.p), 4), "decision": d.choice, "calibrated": d.calibrated}
        if d.raw.get("fallback"):
            entry["fallback"] = True
        rec["gates"].append(entry)
        return d

    # ---- the plan path ----
    def _resolve_filters(self, rec: dict, question: str, plan: QueryPlan, filters: list[Filter]) -> None:
        tables = [plan.source] + ([plan.join.table] if plan.join else [])
        for f in filters:
            if f.op not in ("eq", "in"):
                continue
            col = next((c for t in tables for c in self.profile.table(t).columns if c.name == f.column), None)
            if col is None or col.values is None:
                continue
            vals = f.values if f.op == "in" and f.values is not None else [f.value]
            fixed = []
            for v in vals:
                res = resolve_value(col, v)
                if res.exact is not None:
                    fixed.append(res.exact)
                    continue
                if not res.candidates:
                    raise PlanNotApplicable(f"no stored value of {f.column!r} matches {v!r}")
                d = self._gate(rec, "value", self.agent.decider.choose, self.profile_text,
                               f"Question: {question}\nThe question says {v!r}. "
                               f"Which stored value of column {f.column!r} does it mean?",
                               res.candidates + [NONE_OF_THESE])
                if d is None or d.choice in (None, NONE_OF_THESE):
                    raise PlanNotApplicable(f"no stored value of {f.column!r} matches {v!r}", res.candidates)
                fixed.append(d.choice)
            if f.op == "in":
                f.values = fixed
            else:
                f.value = fixed[0]

    def _measure_filters(self, m: Measure | None) -> list[Filter]:
        if m is None:
            return []
        return list(m.filters) + self._measure_filters(m.numerator) + self._measure_filters(m.denominator)

    def _plan(self, rec: dict, question: str, thinking: bool) -> _Attempt:
        a = self._plan_once(rec, question, thinking)
        self._tried.append(a)
        return a

    def _plan_once(self, rec: dict, question: str, thinking: bool) -> _Attempt:
        src = "plan_think" if thinking else "plan_fast"
        r = self._llm(rec, src, plan_messages(question, self.profile_text), thinking)
        if r is None:
            return _Attempt(src, error="llm_error")
        atype = None
        try:
            raw = extract_json(r.text)
            if raw.get("answer_type") in OPS["answer_type"]:
                atype = raw["answer_type"]
            plan = normalize_plan(raw, self.profile)
            self._resolve_filters(rec, question, plan, plan.filters + self._measure_filters(plan.measure))
            cq = compile_plan(plan, self.profile)
            res = self.store.run(cq.sql, cq.params, timeout_s=self.agent.settings.sql_timeout_s)
            value = extract_value(res, plan)
        except (ParseError, PlanNotApplicable, SQLError) as e:
            return _Attempt(src, answer_type=atype, error=f"{type(e).__name__}: {e}")
        sql = _inline(cq.sql, cq.params)
        return _Attempt(src, value, plan.answer_type, Evidence(sql, res.columns, res.rows))

    # ---- the SQL fallback ----
    def _sql(self, rec: dict, question: str, i: int, hint: str | None, answer_type: str | None) -> _Attempt:
        a = self._sql_once(rec, question, i, hint, answer_type)
        self._tried.append(a)
        return a

    def _sql_once(self, rec: dict, question: str, i: int, hint: str | None, answer_type: str | None) -> _Attempt:
        src = f"sql_{i}"
        r = self._llm(rec, src, sql_messages(question, self.profile_text, hint), False,
                      temperature=0.0 if i == 0 else SQL_SAMPLE_TEMPERATURE)
        if r is None:
            return _Attempt(src, error="llm_error")
        try:
            sql = extract_sql(r.text)
            res = self.store.run(sql, timeout_s=self.agent.settings.sql_timeout_s)
        except (ParseError, SQLError) as e:
            return _Attempt(src, error=f"{type(e).__name__}: {e}")
        atype = answer_type or _infer_type(res)
        return _Attempt(src, _sql_value(res, atype), atype, Evidence(sql, res.columns, res.rows))

    # ---- the whole question ----
    def ask(self, question: str, mode: str | None = None, qid: str | None = None) -> Answer:
        """Answer one question. Never raises: an unexpected failure becomes an abstention (internal_error)."""
        try:
            return self._ask(question, mode, qid)
        except Exception as e:  # last resort, so one bad question never takes down a batch or the UI
            rec = {"id": qid or uuid.uuid4().hex[:12], "question": question, "mode": mode or self.agent.settings.mode,
                   "calls": [], "gates": [], "attempts": [], "candidates": [], "answer_type": None,
                   "final": {"value": None, "abstained": True, "reason": "internal_error", "confidence": 0.0,
                             "path": "error"},
                   "error": f"{type(e).__name__}: {e}"[:500]}
            if self.agent.log:
                self.agent.log.write(rec)
            return Answer(question=question, value=None, answer_type="unknown", abstained=True,
                          reason="internal_error", confidence=0.0, evidence=None,
                          steps=[Step("final", {"path": "error", "reason": "internal_error",
                                                "error": rec["error"], "uncalibrated": False, "gate_skipped": False})])

    def _ask(self, question: str, mode: str | None, qid: str | None) -> Answer:
        s = self.agent.settings
        mode = mode or s.mode
        rec: dict = {"id": qid or uuid.uuid4().hex[:12], "question": question, "mode": mode, "calls": [],
                     "gates": [], "attempts": [], "candidates": [], "answer_type": None, "final": {}}
        steps: list[Step] = []
        self._tried: list[_Attempt] = []
        policy = self.agent.policy
        dec = self.agent.decider

        d = self._gate(rec, "answerable", dec.yes_no, self.profile_text, ANSWERABLE_QUESTION.format(question=question))
        steps.append(Step("answerable", {"p": None if d is None else d.p}))
        if d is not None and not policy.allows("answerable", d.p):
            return self._finish(rec, steps, {})

        route_dec = getattr(dec, "route_decider", dec)  # a decision model may leave this gate to the chat model
        d = self._gate(rec, "route", route_dec.choose, self.profile_text,
                       f"Question: {question}\nanswer = the question is clear enough to answer from these tables; "
                       f"clarify = it is too vague (it does not say what to measure or which items).", ROUTES)
        route = d.choice if d is not None and d.choice in ROUTES else "answer"
        steps.append(Step("route", {"route": route}))
        if route == "clarify":
            return self._finish(rec, steps, {})

        attempts: list[_Attempt] = []
        hint = None
        if route == "answer":
            fast = self._plan(rec, question, thinking=False)
            steps.append(Step("plan", {"value": fast.value, "error": fast.error}))
            attempts.append(fast)
            if mode == "full":
                think_holder: list[_Attempt] = []

                def slow():
                    a = self._plan(rec, question, thinking=True)
                    think_holder.append(a)
                    return a.value if a.error is None else None

                atype = fast.answer_type or "number"
                cres = cascade(lambda: fast.value if fast.error is None else None, slow, lambda a, b: None,
                               agree=lambda a, b: normalize_value(a, atype) == normalize_value(b, atype))
                think = think_holder[0]
                steps.append(Step("plan_think", {"value": think.value, "error": think.error}))
                attempts.insert(0, think)
                if cres.path == "consensus":
                    rec["answer_type"] = think.answer_type or fast.answer_type
                    rec["candidates"] = [_cand(think, s.plan_think_weight), _cand(fast, 1.0)]
                    return self._finish(rec, steps, {a.source: a for a in attempts}, consensus=True)
            hint = "; ".join(a.error for a in attempts if a.error) or None

        need_sql = mode == "full" or all(a.error for a in attempts)
        if need_sql:
            atype = next((a.answer_type for a in attempts if a.answer_type), None)
            k = s.k_full if mode == "full" else s.k_fast
            for i in range(k):
                a = self._sql(rec, question, i, hint, atype)
                attempts.append(a)
            steps.append(Step("sql", {"values": [a.value for a in attempts if a.source.startswith("sql")]}))

        ok = [a for a in attempts if a.error is None and a.value is not None]
        rec["answer_type"] = next((a.answer_type for a in ok if a.source.startswith("plan")),
                                  ok[0].answer_type if ok else None)
        weights = {"plan_think": s.plan_think_weight}
        rec["candidates"] = [_cand(a, weights.get(a.source, 1.0)) for a in ok]
        if not ok:
            calls = rec["calls"]
            all_failed = bool(calls) and all(c["error"] for c in calls)
            rec["final"] = {"reason": "llm_error" if all_failed else "no_valid_query"}
            return self._finish(rec, steps, {})

        atype = rec["answer_type"] or "number"
        res = vote([Candidate(c["value"], c["source"], c["weight"]) for c in rec["candidates"]], atype,
                   policy.threshold("vote_share"))
        if res.split:
            groups = res.groups[:JUDGE_TOP]
            by_src = {a.source: a for a in ok}
            options = [_describe(g.members[0].value, by_src[g.members[0].source].evidence, i)
                       for i, g in enumerate(groups)]
            d = self._gate(rec, "judge", dec.choose, self.profile_text,
                           f"Question: {question}\nWhich candidate answer is correct?", options)
            if d is not None and d.choice in options:
                rec["gates"][-1]["value"] = groups[options.index(d.choice)].members[0].value
        return self._finish(rec, steps, {a.source: a for a in ok})

    def _finish(self, rec: dict, steps: list[Step], attempts: dict[str, _Attempt], consensus: bool = False) -> Answer:
        rec["attempts"] = [{"source": a.source, "value": a.value, "answer_type": a.answer_type, "error": a.error,
                            "sql": a.evidence.sql if a.evidence else None} for a in self._tried]
        if consensus:
            rec["final"] = {"path": "consensus"}
        final = finalize(rec, self.agent.policy)
        rec["final"] = final
        skipped = bool(final.get("gate_skipped"))
        uncalibrated = skipped or any(g.get("calibrated") is False for g in rec["gates"])
        steps.append(Step("final", {"path": final["path"], "reason": final["reason"], "uncalibrated": uncalibrated,
                                    "gate_skipped": skipped}))
        evidence = None
        if not final["abstained"]:
            atype = rec["answer_type"] or "number"
            key = normalize_value(final["value"], atype)
            for c in rec["candidates"]:
                if normalize_value(c["value"], atype) == key and c["source"] in attempts:
                    evidence = attempts[c["source"]].evidence
                    break
        if self.agent.log:
            self.agent.log.write(rec)
        return Answer(question=rec["question"], value=final["value"], answer_type=rec["answer_type"] or "unknown",
                      abstained=final["abstained"], reason=final["reason"], confidence=final["confidence"],
                      evidence=evidence, steps=steps)


def _cand(a: _Attempt, weight: float) -> dict:
    return {"value": a.value, "source": a.source, "weight": weight}


def _describe(value: Any, ev: Evidence | None, i: int) -> str:
    text = f"[{i + 1}] answer {value!r}"
    if ev is not None:
        text += f" from SQL: {ev.sql[:400]} ; first rows: {ev.rows[:5]!r}"
    return text


def _inline(sql: str, params: list[Any]) -> str:
    """Readable SQL for evidence: parameters written in place (display only, never executed)."""
    out, it = [], iter(params)
    for ch in sql:
        if ch == "?":
            v = next(it, None)
            out.append(repr(str(v)) if not isinstance(v, (int, float)) else str(v))
        else:
            out.append(ch)
    return "".join(out)


def _infer_type(res: QueryResult) -> str:
    if len(res.rows) > 1:
        return "list"
    if not res.rows:
        return "number"
    v = res.rows[0][-1]
    first = res.rows[0][0]
    if len(res.rows[0]) > 1 and isinstance(first, str) and isinstance(v, (int, float)):
        return "name"  # a label with its value, e.g. "which item sold most" -> (item, total)
    if isinstance(v, bool):
        return "yes_no"
    if isinstance(v, (int, float)):
        return "number"
    return "name"


def _sql_value(res: QueryResult, atype: str) -> Any:
    if not res.rows:
        return None
    if atype == "list":
        return [r[0] for r in res.rows]
    if atype == "name":
        return res.rows[0][0]
    v = res.rows[0][-1]
    if atype == "number" and isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if atype == "yes_no" and isinstance(v, (int, float)):
        return bool(v > 0)
    return v


def ask(data: str | Path | pd.DataFrame | dict[str, pd.DataFrame], question: str, *, mode: str | None = None,
        log_path: str | Path | None = None, **settings_overrides) -> Answer:
    """One-call API: load a file (or DataFrame) and answer one question."""
    settings = Settings.from_env(**settings_overrides)
    llm, decider = _default_clients(settings)
    agent = Agent(settings, llm, decider, log_path)
    if isinstance(data, pd.DataFrame):
        sess = agent.load_frames({"data": data})
    elif isinstance(data, dict):
        sess = agent.load_frames(data)
    else:
        sess = agent.load(data)
    return sess.ask(question, mode=mode)
