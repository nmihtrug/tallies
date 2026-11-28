"""The query plan: a small, generic JSON language the model writes instead of free SQL.

Only domain-neutral operations live here. A question these cannot express goes to the SQL fallback.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Agg = Literal["count", "count_distinct", "sum", "avg", "min", "max", "ratio"]
FilterOp = Literal["eq", "in", "contains", "range", "is_null"]
Unit = Literal["day", "week", "month", "quarter", "year"]
AnswerType = Literal["number", "name", "list", "percent", "yes_no", "date"]

OPS: dict[str, list[str]] = {
    "measure.agg": ["count", "count_distinct", "sum", "avg", "min", "max", "ratio"],
    "filters.op": ["eq", "in", "contains", "range", "is_null"],
    "time.unit": ["day", "week", "month", "quarter", "year"],
    "order": ["asc", "desc"],
    "compare.output": ["diff", "pct"],
    "answer_type": ["number", "name", "list", "percent", "yes_no", "date"],
}


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Filter(_M):
    column: str
    op: FilterOp
    value: Any = None
    values: list[Any] | None = None
    low: Any = None
    high: Any = None


class RelativePeriod(_M):
    unit: Unit
    offset: int  # 0 = the latest period in the data, -1 = the one before


class TimeWindow(_M):
    column: str
    start: date | None = None  # inclusive
    end: date | None = None  # exclusive
    relative: RelativePeriod | None = None


class Measure(_M):
    agg: Agg
    column: str | None = None
    filters: list[Filter] = Field(default_factory=list)
    numerator: Measure | None = None
    denominator: Measure | None = None


class Join(_M):
    table: str
    left_on: str
    right_on: str


class Compare(_M):
    base: TimeWindow
    output: Literal["diff", "pct"]


class QueryPlan(_M):
    source: str
    join: Join | None = None
    measure: Measure
    filters: list[Filter] = Field(default_factory=list)
    time: TimeWindow | None = None
    group_by: list[str] = Field(default_factory=list)
    time_bucket: tuple[str, Unit] | None = None
    order: Literal["asc", "desc"] | None = None
    top_k: int | None = Field(default=None, ge=1)
    compare: Compare | None = None
    answer_type: AnswerType
    unsupported: str | None = None
    repairs: list[str] = Field(default_factory=list, exclude=True)


Measure.model_rebuild()
