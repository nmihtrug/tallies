"""Public result types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

MAX_EVIDENCE_ROWS = 20


def to_jsonable(v: Any) -> Any:
    """Convert values (datetimes, numpy scalars, tuples, sets) into JSON-friendly ones."""
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): to_jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [to_jsonable(x) for x in v]
    if hasattr(v, "item") and callable(v.item):  # numpy / pandas scalars
        try:
            return to_jsonable(v.item())
        except (ValueError, TypeError):
            pass
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


@dataclass
class Evidence:
    sql: str
    columns: list[str]
    rows: list[tuple]

    def __post_init__(self) -> None:
        self.rows = list(self.rows)[:MAX_EVIDENCE_ROWS]


@dataclass
class Step:
    name: str
    detail: dict = field(default_factory=dict)


@dataclass
class Answer:
    question: str
    value: Any
    answer_type: str
    abstained: bool
    reason: str | None
    confidence: float
    evidence: Evidence | None
    steps: list[Step] = field(default_factory=list)

    def to_dict(self) -> dict:
        return to_jsonable({
            "question": self.question,
            "value": self.value,
            "answer_type": self.answer_type,
            "abstained": self.abstained,
            "reason": self.reason,
            "confidence": self.confidence,
            "evidence": None if self.evidence is None else {
                "sql": self.evidence.sql,
                "columns": self.evidence.columns,
                "rows": self.evidence.rows,
            },
            "steps": [{"name": s.name, "detail": s.detail} for s in self.steps],
        })
