"""Repair the format mistakes small models make in plans, and resolve filter values to stored ones."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from rapidfuzz import fuzz

from tallies.plan.compile import PlanNotApplicable
from tallies.plan.schema import QueryPlan
from tallies.profile import ColumnProfile, Profile
from tallies.text import fold

CANDIDATE_SCORE = 60  # loose on purpose: a decider picks among candidates, with "none of these"
MAX_CANDIDATES = 5

_AGG = {
    "total": "sum", "sum": "sum", "add": "sum", "tong": "sum",
    "average": "avg", "avg": "avg", "mean": "avg", "trung binh": "avg",
    "number": "count", "how many": "count", "count": "count", "so luong": "count", "bao nhieu": "count",
    "distinct": "count_distinct", "unique": "count_distinct", "count distinct": "count_distinct",
    "count_distinct": "count_distinct", "nunique": "count_distinct",
    "maximum": "max", "max": "max", "highest": "max", "largest": "max",
    "minimum": "min", "min": "min", "lowest": "min", "smallest": "min",
    "ratio": "ratio", "share": "ratio", "proportion": "ratio", "percent": "ratio", "percentage": "ratio",
}
_OP = {
    "=": "eq", "==": "eq", "eq": "eq", "equals": "eq", "is": "eq", "equal": "eq",
    "like": "contains", "contains": "contains", "includes": "contains", "has": "contains", "ilike": "contains",
    "in": "in", "one of": "in", "any of": "in",
    "range": "range", "between": "range", ">=": "range", ">": "range", "<=": "range", "<": "range",
    "gte": "range", "gt": "range", "lte": "range", "lt": "range",
    "is_null": "is_null", "is null": "is_null", "null": "is_null", "empty": "is_null", "missing": "is_null",
}
_ANSWER = {
    "number": "number", "int": "number", "integer": "number", "float": "number", "numeric": "number",
    "count": "number", "amount": "number", "money": "number", "sum": "number", "value": "number",
    "name": "name", "string": "name", "text": "name", "category": "name", "label": "name", "entity": "name",
    "list": "list", "array": "list", "names": "list", "items": "list",
    "percent": "percent", "percentage": "percent", "%": "percent", "ratio": "percent",
    "yes_no": "yes_no", "yesno": "yes_no", "bool": "yes_no", "boolean": "yes_no", "yes/no": "yes_no",
    "date": "date", "datetime": "date", "time": "date", "day": "date",
}
_ORDER = {"desc": "desc", "descending": "desc", "highest": "desc", "most": "desc", "top": "desc",
          "asc": "asc", "ascending": "asc", "lowest": "asc", "least": "asc", "bottom": "asc"}
_SQUASH = re.compile(r"[\W_]+")


@dataclass
class Resolution:
    exact: str | None
    candidates: list[str] = field(default_factory=list)


def _key(s: str) -> str:
    return _SQUASH.sub("", fold(s))


def resolve_value(col: ColumnProfile, value: Any) -> Resolution:
    """Map a value from the question to a stored value of a category column."""
    if col.values is None:
        return Resolution(str(value), [])
    v = str(value)
    if v in col.values:
        return Resolution(v)
    by_key = {}
    for stored in col.values:
        by_key.setdefault(_key(stored), stored)
    if _key(v) in by_key:
        return Resolution(by_key[_key(v)])
    fv, kv = fold(v), _key(v)
    scored = [(max(fuzz.WRatio(fv, fold(s)), fuzz.ratio(kv, _key(s))), s) for s in col.values]
    scored = sorted((x for x in scored if x[0] >= CANDIDATE_SCORE), key=lambda x: -x[0])
    return Resolution(None, [s for _, s in scored[:MAX_CANDIDATES]])


class _Repairer:
    def __init__(self, profile: Profile):
        self.profile = profile
        self.repairs: list[str] = []
        self.cols: dict[str, str] = {}

    def note(self, msg: str) -> None:
        self.repairs.append(msg)

    def word(self, value: Any, table: dict[str, str], what: str) -> Any:
        if not isinstance(value, str):
            return value
        k = fold(value).replace("-", " ").strip()
        if k in table and table[k] != value:
            self.note(f"{what} {value!r} -> {table[k]!r}")
            return table[k]
        return value

    def column(self, name: Any) -> Any:
        if not isinstance(name, str) or not self.cols or name in self.cols.values():
            return name
        real = self.cols.get(_key(name))
        if real:
            self.note(f"column {name!r} -> {real!r}")
            return real
        return name

    def referenced(self, plan: dict) -> list[str]:
        out = []

        def measure(m: Any) -> None:
            if isinstance(m, dict):
                out.append(m.get("column"))
                for f in m.get("filters") or []:
                    if isinstance(f, dict):
                        out.append(f.get("column"))
                measure(m.get("numerator"))
                measure(m.get("denominator"))

        measure(plan.get("measure"))
        out += [f.get("column") for f in plan.get("filters") or [] if isinstance(f, dict)]
        gb = plan.get("group_by")
        out += [gb] if isinstance(gb, str) else list(gb or [])
        if isinstance(plan.get("time"), dict):
            out.append(plan["time"].get("column"))
        return [c for c in out if isinstance(c, str)]

    def source(self, plan: dict) -> None:
        names = [t.name for t in self.profile.tables]
        src = plan.get("source")
        if src in names:
            return
        by_key = {_key(n): n for n in names}
        if isinstance(src, str) and _key(src) in by_key:
            plan["source"] = by_key[_key(src)]
            self.note(f"source {src!r} -> {plan['source']!r}")
            return
        if len(names) == 1:
            plan["source"] = names[0]
            self.note(f"source {src!r} -> {names[0]!r} (only table)")
            return
        refs = {_key(c) for c in self.referenced(plan)}
        scores = {t.name: sum(_key(c.name) in refs for c in t.columns) for t in self.profile.tables}
        best = sorted(scores.items(), key=lambda kv: -kv[1])
        if best and best[0][1] > 0 and (len(best) == 1 or best[0][1] > best[1][1]):
            plan["source"] = best[0][0]
            self.note(f"source {src!r} -> {best[0][0]!r} (holds the referenced columns)")
            return
        raise PlanNotApplicable(f"unknown table {src!r}", names)

    def add_join(self, plan: dict) -> None:
        """Columns the plan uses that live in another table reachable by a detected join key -> add the join."""
        src = plan["source"]
        local = {_key(c.name) for c in self.profile.table(src).columns}
        missing = {_key(c) for c in self.referenced(plan)} - local
        if not missing:
            return
        for a, ca, b, cb in self.profile.join_keys:
            if src not in (a, b):
                continue
            other, left, right = (b, ca, cb) if a == src else (a, cb, ca)
            if missing <= {_key(c.name) for c in self.profile.table(other).columns}:
                plan["join"] = {"table": other, "left_on": left, "right_on": right}
                self.note(f"join {src}.{left} = {other}.{right} added for columns {sorted(missing)}")
                return

    def filt(self, f: Any) -> Any:
        if not isinstance(f, dict):
            return f
        f = dict(f)
        raw_op = f.get("op")
        f["op"] = self.word(raw_op, _OP, "op")
        f["column"] = self.column(f.get("column"))
        if f["op"] == "range" and isinstance(raw_op, str) and raw_op.strip() in (">", ">=", "gt", "gte", "<", "<=", "lt", "lte"):
            if "value" in f and f.get("low") is None and f.get("high") is None:
                side = "low" if raw_op.strip() in (">", ">=", "gt", "gte") else "high"
                f[side] = f.pop("value")
                self.note(f"op {raw_op!r} value -> {side}")
        if f["op"] == "in":
            vals = f.get("values", f.get("value"))
            if not isinstance(vals, list):
                vals = [vals]
                self.note(f"scalar in-value on {f['column']!r} -> list")
            f["values"] = vals
        if f["op"] == "eq" and isinstance(f.get("value"), list):
            f["op"], f["values"] = "in", f["value"]
            self.note(f"eq with a list on {f['column']!r} -> in")
        return f

    def measure(self, m: Any) -> Any:
        if not isinstance(m, dict):
            return m
        m = dict(m)
        m["agg"] = self.word(m.get("agg"), _AGG, "agg")
        m["column"] = self.column(m.get("column"))
        m["filters"] = [self.filt(f) for f in m.get("filters") or []]
        for side in ("numerator", "denominator"):
            if m.get(side) is not None:
                m[side] = self.measure(m[side])
        return m

    def window(self, w: Any) -> Any:
        if isinstance(w, dict):
            w = dict(w)
            w["column"] = self.column(w.get("column"))
            rel = w.get("relative")
            if isinstance(rel, dict) and isinstance(rel.get("offset"), str):
                try:
                    rel["offset"] = int(rel["offset"])
                except ValueError:
                    pass
        return w

    @staticmethod
    def infer_answer_type(plan: dict) -> str:
        m = plan.get("measure") if isinstance(plan.get("measure"), dict) else {}
        cmp = plan.get("compare") if isinstance(plan.get("compare"), dict) else {}
        if m.get("agg") == "ratio" or cmp.get("output") == "pct":
            return "percent"
        grouped = bool(plan.get("group_by") or plan.get("time_bucket"))
        if grouped:
            k = plan.get("top_k")
            return "name" if k in (1, "1") else "list"
        return "number"

    def run(self, raw: Any) -> QueryPlan:
        if not isinstance(raw, dict) or ("measure" not in raw and not raw.get("group_by")):
            raise PlanNotApplicable("the plan JSON has no `measure`")
        plan = copy.deepcopy(raw)
        if not plan.get("measure") and plan.get("group_by"):
            plan["measure"] = {"agg": "count"}  # "who rents P102?" -> list the groups
            self.note("missing measure with group_by -> count")
        self.source(plan)
        j = plan.get("join")
        if j is not None and not (isinstance(j, dict) and all(isinstance(j.get(k), str) for k in ("table", "left_on", "right_on"))):
            plan["join"] = None
            self.note(f"incomplete join {j!r} dropped")
        if not isinstance(plan.get("join"), dict):
            self.add_join(plan)
        tables = [plan["source"]] + ([plan["join"]["table"]] if isinstance(plan.get("join"), dict) else [])
        for t in self.profile.tables:
            if t.name in tables:
                for c in t.columns:
                    self.cols.setdefault(_key(c.name), c.name)
        plan["measure"] = self.measure(plan.get("measure"))
        plan["filters"] = [self.filt(f) for f in plan.get("filters") or []]
        gb = plan.get("group_by")
        if isinstance(gb, str):
            gb = [gb]
            self.note("group_by string -> list")
        plan["group_by"] = [self.column(g) for g in gb or []]
        if plan.get("time") is not None:
            plan["time"] = self.window(plan["time"])
            t = plan["time"]
            if isinstance(t, dict) and not (t.get("start") or t.get("end") or t.get("relative")):
                raise PlanNotApplicable("time window has no start, end or relative period", self.repairs)
        if isinstance(plan.get("compare"), dict) and plan["compare"].get("base") is not None:
            plan["compare"]["base"] = self.window(plan["compare"]["base"])
        tb = plan.get("time_bucket")
        if isinstance(tb, dict):
            plan["time_bucket"] = [self.column(tb.get("column")), tb.get("unit")]
            self.note("time_bucket object -> [column, unit]")
        elif isinstance(tb, list) and tb:
            plan["time_bucket"] = [self.column(tb[0])] + tb[1:]
        if plan.get("time_bucket") and plan["time_bucket"][0] in plan["group_by"]:
            plan["group_by"] = [g for g in plan["group_by"] if g != plan["time_bucket"][0]]
            self.note(f"group_by {plan['time_bucket'][0]!r} dropped: it is the time_bucket column")
        tk = plan.get("top_k")
        if isinstance(tk, str):
            plan["top_k"] = int(tk) if tk.strip().isdigit() else None
            self.note(f"top_k {tk!r} -> {plan['top_k']!r}")
        elif tk == 0:
            plan["top_k"] = None
        plan["order"] = self.word(plan.get("order"), _ORDER, "order")
        plan["answer_type"] = self.word(plan.get("answer_type"), _ANSWER, "answer_type")
        if not plan.get("answer_type"):
            plan["answer_type"] = self.infer_answer_type(plan)
            self.note(f"answer_type missing -> {plan['answer_type']!r}")
        k = plan.get("top_k")
        if plan["answer_type"] == "name" and isinstance(k, int) and k > 1 and (plan.get("group_by") or plan.get("time_bucket")):
            plan["answer_type"] = "list"
            self.note(f"answer_type 'name' with top_k {k} -> 'list'")
        if isinstance(plan.get("unsupported"), bool):
            plan["unsupported"] = "unsupported" if plan["unsupported"] else None
        try:
            qp = QueryPlan.model_validate(plan)
        except ValidationError as e:
            msgs = [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:5]]
            raise PlanNotApplicable("invalid plan: " + "; ".join(msgs), self.repairs) from None
        qp.repairs = self.repairs
        return qp


def normalize_plan(raw: dict, profile: Profile) -> QueryPlan:
    rep = _Repairer(profile)
    try:
        return rep.run(raw)
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise PlanNotApplicable(f"malformed plan ({type(e).__name__}: {e})", rep.repairs) from None
