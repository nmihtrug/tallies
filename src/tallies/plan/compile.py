"""Compile a QueryPlan into parameterised DuckDB SQL, and read the answer back out."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from rapidfuzz import fuzz, process

from tallies.plan.schema import Filter, Measure, QueryPlan, TimeWindow
from tallies.profile import ColumnProfile, Profile
from tallies.store import QueryResult
from tallies.text import fold

_BUCKET = {
    "day": "strftime({c}, '%Y-%m-%d')",
    "week": "strftime({c}, '%G-W%V')",
    "month": "strftime({c}, '%Y-%m')",
    "quarter": "CAST(year({c}) AS VARCHAR) || '-Q' || CAST(quarter({c}) AS VARCHAR)",
    "year": "CAST(year({c}) AS VARCHAR)",
}
_FOLD_SQL = "replace(replace(strip_accents(lower(CAST({c} AS VARCHAR))), 'đ', 'd'), 'Đ', 'd')"


class PlanNotApplicable(Exception):
    def __init__(self, reason: str, hints: list[str] | None = None):
        self.reason, self.hints = reason, list(hints or [])
        super().__init__(reason + (f" (did you mean: {', '.join(self.hints)})" if self.hints else ""))


@dataclass
class CompiledQuery:
    sql: str
    params: list[Any] = field(default_factory=list)


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _shift_month(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def period(anchor: date, unit: str, offset: int) -> tuple[date, date]:
    """[start, end) of the period `offset` steps from the one holding `anchor`."""
    if unit == "day":
        s = anchor + timedelta(days=offset)
        return s, s + timedelta(days=1)
    if unit == "week":
        s = anchor - timedelta(days=anchor.weekday()) + timedelta(weeks=offset)
        return s, s + timedelta(weeks=1)
    if unit == "month":
        s = _shift_month(date(anchor.year, anchor.month, 1), offset)
        return s, _shift_month(s, 1)
    if unit == "quarter":
        s = _shift_month(date(anchor.year, 3 * ((anchor.month - 1) // 3) + 1, 1), 3 * offset)
        return s, _shift_month(s, 3)
    s = date(anchor.year + offset, 1, 1)
    return s, date(s.year + 1, 1, 1)


class _Ctx:
    def __init__(self, plan: QueryPlan, profile: Profile):
        self.plan, self.profile = plan, profile
        try:
            src = profile.table(plan.source)
        except KeyError:
            raise PlanNotApplicable(f"unknown table {plan.source!r}", [t.name for t in profile.tables]) from None
        self.cols: dict[str, tuple[str, ColumnProfile]] = {c.name: ("s", c) for c in src.columns}
        if plan.join:
            j = plan.join
            try:
                jt = profile.table(j.table)
            except KeyError:
                raise PlanNotApplicable(f"unknown join table {j.table!r}", [t.name for t in profile.tables]) from None
            ok = {(plan.source, j.left_on, j.table, j.right_on), (j.table, j.right_on, plan.source, j.left_on)}
            if not ok & set(profile.join_keys):
                raise PlanNotApplicable(f"join {plan.source}.{j.left_on} = {j.table}.{j.right_on} is not on a detected key")
            for c in jt.columns:
                self.cols.setdefault(c.name, ("j", c))

    def col(self, name: str) -> tuple[str, ColumnProfile]:
        if name in self.cols:
            alias, prof = self.cols[name]
            return f"{alias}.{q(name)}", prof
        close = process.extract(fold(name), {k: fold(k) for k in self.cols}, scorer=fuzz.WRatio, limit=3)
        raise PlanNotApplicable(f"unknown column {name!r}", [k for _, score, k in close if score >= 60])

    def from_clause(self) -> str:
        sql = f"FROM {q(self.plan.source)} AS s"
        if self.plan.join:
            j = self.plan.join
            sql += f" LEFT JOIN {q(j.table)} AS j ON s.{q(j.left_on)} = j.{q(j.right_on)}"
        return sql

    def filt(self, f: Filter) -> tuple[str, list[Any]]:
        c, prof = self.col(f.column)
        is_time = prof.dtype == "datetime"
        if f.op == "is_null":
            return f"{c} IS NULL", []
        if f.op == "contains":
            return f"{_FOLD_SQL.format(c=c)} LIKE ?", [f"%{fold(str(f.value))}%"]
        if f.op in ("in", "eq"):
            vals = (f.values if f.values is not None else [f.value]) if f.op == "in" else [f.value]
            if not vals:
                raise PlanNotApplicable(f"filter on {f.column!r} has an empty value list")
            if prof.dtype == "text":  # accent- and case-insensitive, like the question
                lhs, params = _FOLD_SQL.format(c=c), [fold(str(v)) for v in vals]
            elif is_time:
                lhs, params = f"CAST({c} AS DATE)", [self._val(v, prof) for v in vals]
            else:
                lhs, params = c, [self._val(v, prof) for v in vals]
            if len(params) == 1:
                return f"{lhs} = ?", params
            return f"{lhs} IN ({', '.join('?' * len(params))})", params
        parts, params = [], []
        lo = self._val(f.low, prof) if f.low is not None else None
        if lo is not None:
            parts.append(f"{c} >= ?")
            params.append(lo)
        if f.high is not None:
            hi = self._val(f.high, prof)
            if is_time and isinstance(hi, date) and not isinstance(hi, datetime):
                # A date range is inclusive, except that 2026-02-01 .. 2026-03-01 is how models write
                # "February": an end on the first of a month, from a month start, is the exclusive bound.
                lo_d = lo.date() if isinstance(lo, datetime) else lo
                lo_day = lo_d.day if isinstance(lo_d, date) else 1
                month_span = hi.day == 1 and lo_day == 1 and (lo_d is None or lo_d < hi)
                parts.append(f"{c} < ?")
                params.append(hi if month_span else hi + timedelta(days=1))
            else:
                parts.append(f"{c} <= ?")
                params.append(hi)
        if not parts:
            raise PlanNotApplicable(f"range filter on {f.column!r} has neither low nor high")
        return " AND ".join(parts), params

    @staticmethod
    def _val(v: Any, prof: ColumnProfile) -> Any:
        if prof.dtype == "datetime" and isinstance(v, str):
            try:
                return date.fromisoformat(v[:10])
            except ValueError:
                raise PlanNotApplicable(f"{v!r} is not a date (use YYYY-MM-DD)") from None
        if prof.dtype == "number" and isinstance(v, str):
            try:
                return float(v.replace(",", ""))
            except ValueError:
                raise PlanNotApplicable(f"{v!r} is not a number") from None
        return v

    def window(self, w: TimeWindow) -> tuple[str, list[Any]]:
        c, prof = self.col(w.column)
        if prof.dtype != "datetime":
            raise PlanNotApplicable(f"time column {w.column!r} is not a date column",
                                    [x for x, (_, p) in self.cols.items() if p.dtype == "datetime"])
        if w.relative:
            anchor = self.profile.max_date()
            if anchor is None:
                raise PlanNotApplicable("the data has no dates to anchor a relative period")
            start, end = period(anchor.date(), w.relative.unit, w.relative.offset)
        else:
            start, end = w.start, w.end
        parts, params = [], []
        if start:
            parts.append(f"{c} >= ?")
            params.append(start)
        if end:
            parts.append(f"{c} < ?")
            params.append(end)
        if not parts:
            raise PlanNotApplicable(f"time window on {w.column!r} has no start, end or relative period")
        return " AND ".join(parts), params

    def measure(self, m: Measure) -> tuple[str, list[Any]]:
        if m.agg == "ratio":
            if not (m.numerator and m.denominator):
                raise PlanNotApplicable("ratio needs a numerator and a denominator")
            ns, np_ = self.measure(m.numerator)
            ds, dp = self.measure(m.denominator)
            return f"(CAST({ns} AS DOUBLE) / NULLIF({ds}, 0))", np_ + dp
        if m.agg == "count" and not m.column:
            expr = "count(*)"
        else:
            if not m.column:
                raise PlanNotApplicable(f"{m.agg} needs a column")
            c, prof = self.col(m.column)
            if m.agg in ("sum", "avg") and prof.dtype != "number":
                raise PlanNotApplicable(f"{m.agg} needs a number column; {m.column!r} is {prof.dtype}",
                                        [x for x, (_, p) in self.cols.items() if p.dtype == "number"])
            expr = {"count": f"count({c})", "count_distinct": f"count(DISTINCT {c})"}.get(m.agg, f"{m.agg}({c})")
        params: list[Any] = []
        if m.filters:
            conds = []
            for f in m.filters:
                s, p = self.filt(f)
                conds.append(s)
                params += p
            expr += f" FILTER (WHERE {' AND '.join(conds)})"
        return expr, params

    def where(self, extra: TimeWindow | None) -> tuple[str, list[Any]]:
        conds, params = [], []
        for f in self.plan.filters:
            s, p = self.filt(f)
            conds.append(f"({s})")
            params += p
        if extra is not None:
            s, p = self.window(extra)
            conds.append(f"({s})")
            params += p
        return (" WHERE " + " AND ".join(conds) if conds else ""), params


def compile_plan(plan: QueryPlan, profile: Profile) -> CompiledQuery:
    if plan.unsupported:
        raise PlanNotApplicable(f"the plan says it cannot express this: {plan.unsupported}")
    ctx = _Ctx(plan, profile)
    m_sql, m_params = ctx.measure(plan.measure)
    frm = ctx.from_clause()

    if plan.compare:
        if plan.group_by or plan.time_bucket:
            raise PlanNotApplicable("compare cannot be combined with group_by or time_bucket")
        if plan.time is None:
            raise PlanNotApplicable("compare needs `time` for the current period")
        cw, cp = ctx.where(plan.time)
        bw, bp = ctx.where(plan.compare.base)
        out = "cur.v - base.v" if plan.compare.output == "diff" else "(cur.v - base.v) * 100.0 / NULLIF(base.v, 0)"
        sql = (f"WITH cur AS (SELECT {m_sql} AS v {frm}{cw}), base AS (SELECT {m_sql} AS v {frm}{bw}) "
               f"SELECT {out} AS value FROM cur, base")
        return CompiledQuery(sql, m_params + cp + m_params + bp)

    keys: list[str] = []
    for g in plan.group_by:
        keys.append(ctx.col(g)[0])
    if plan.time_bucket:
        c, prof = ctx.col(plan.time_bucket[0])
        if prof.dtype != "datetime":
            raise PlanNotApplicable(f"time_bucket column {plan.time_bucket[0]!r} is not a date column")
        keys.append(_BUCKET[plan.time_bucket[1]].format(c=c))
    w_sql, w_params = ctx.where(plan.time)
    if keys:
        sel = ", ".join(f"{k} AS k{i}" for i, k in enumerate(keys))
        sql = f"SELECT {sel}, {m_sql} AS value {frm}{w_sql} GROUP BY {', '.join(f'k{i}' for i in range(len(keys)))}"
        sql += f" ORDER BY value {(plan.order or 'desc').upper()} NULLS LAST, k0"
        if plan.top_k:
            sql += f" LIMIT {int(plan.top_k)}"
    else:
        sql = f"SELECT {m_sql} AS value {frm}{w_sql}"
    return CompiledQuery(sql, m_params + w_params)


def extract_value(result: QueryResult, plan: QueryPlan) -> Any:
    rows = result.rows
    if not rows:
        return None
    grouped = bool(plan.group_by or plan.time_bucket) and not plan.compare
    t = plan.answer_type
    if t == "list":
        return [r[0] for r in rows] if grouped else [r[-1] for r in rows]
    if t == "name" or (t == "date" and grouped):
        return rows[0][0]
    v = rows[0][-1]
    if v is None:
        return None
    if t == "yes_no":
        return bool(v > 0) if isinstance(v, (int, float)) else bool(v)
    if t == "percent":
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise PlanNotApplicable(f"answer_type percent needs a number, the query returned {type(v).__name__}")
        if plan.measure.agg == "ratio" and not plan.compare:
            v = v * 100
        return round(float(v), 2)
    if t == "number" and isinstance(v, (int, float)):
        return float(v) if not isinstance(v, bool) else v
    return v
