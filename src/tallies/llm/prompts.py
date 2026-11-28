"""Prompts for the plan writer, the SQL writer and the LLM-based decider."""

from __future__ import annotations

import json
import string

from tallies.plan.schema import OPS

_PLAN_SYSTEM = """You turn a question about spreadsheet tables into a JSON query plan. Output only the JSON object.

Plan fields:
- "source": table name. "join": optional {{"table", "left_on", "right_on"}}, only on a listed join key.
- "measure": {{"agg", "column", "filters", "numerator", "denominator"}}.
  agg is one of: {agg}. "count" needs no column (counts rows). "ratio" uses numerator/denominator
  measures; numerator usually has its own "filters".
- "filters": list of {{"column", "op", "value" | "values" | "low"/"high"}}. op is one of: {op}.
  Use values exactly as listed in the table description. Dates are YYYY-MM-DD.
- "time": optional {{"column", "start", "end"}} (end exclusive) or {{"column", "relative": {{"unit", "offset"}}}}.
  unit is one of: {unit}. offset 0 = the latest period in the data ("this month"), -1 = the one before.
- "group_by": list of columns. "time_bucket": optional [date column, unit] to group by period.
- "order": {order}. "top_k": integer.
- "compare": optional {{"base": <time window>, "output": "diff" | "pct"}} to compare "time" with "base".
  output is one of: {output}.
- "answer_type": one of {answer}.
- "unsupported": a short reason, when the question cannot be expressed with these fields.

Rules: use exact column names from the description. Never invent columns or values. If the data lacks
what the question asks for, set "unsupported".
Counting: "count" counts rows. Use count_distinct only on an id column, when one thing (an order, an
invoice) spans several rows. When the question asks how many units were sold and a quantity column
exists, sum the quantity column."""

_EXAMPLES = [
    ("What was total revenue in March 2026?",
     {"source": "sales", "measure": {"agg": "sum", "column": "Amount"},
      "time": {"column": "Date", "start": "2026-03-01", "end": "2026-04-01"}, "answer_type": "number"}),
    ("Món nào bán được nhiều tiền nhất tháng trước?",
     {"source": "ban_hang", "measure": {"agg": "sum", "column": "Thành tiền"}, "group_by": ["Món"],
      "order": "desc", "top_k": 1, "time": {"column": "Ngày", "relative": {"unit": "month", "offset": -1}},
      "answer_type": "name"}),
    ("What share of orders were paid by card?",
     {"source": "orders", "answer_type": "percent",
      "measure": {"agg": "ratio",
                  "numerator": {"agg": "count", "filters": [{"column": "Payment", "op": "eq", "value": "Card"}]},
                  "denominator": {"agg": "count"}}}),
    ("Doanh thu tháng này tăng bao nhiêu phần trăm so với tháng trước?",
     {"source": "ban_hang", "measure": {"agg": "sum", "column": "Thành tiền"}, "answer_type": "percent",
      "time": {"column": "Ngày", "relative": {"unit": "month", "offset": 0}},
      "compare": {"base": {"column": "Ngày", "relative": {"unit": "month", "offset": -1}}, "output": "pct"}}),
]

_SQL_SYSTEM = """You write one DuckDB SQL SELECT query that answers a question about the tables described.
Quote every table and column name with double quotes. Return only the query in a ```sql block.
The answer must be in the result: one row with the value, or one row per item for a list (item first).
Use only the tables and columns described. Read-only: SELECT or WITH ... SELECT only."""


def plan_messages(question: str, profile_text: str) -> list[dict]:
    system = _PLAN_SYSTEM.format(
        agg=", ".join(OPS["measure.agg"]), op=", ".join(OPS["filters.op"]), unit=", ".join(OPS["time.unit"]),
        order=" | ".join(OPS["order"]), output=", ".join(OPS["compare.output"]),
        answer=", ".join(OPS["answer_type"]))
    shots = "\n\n".join(f"Question: {q}\nPlan: {json.dumps(p, ensure_ascii=False)}" for q, p in _EXAMPLES)
    return [
        {"role": "system", "content": system + "\n\nExamples (their tables differ from yours):\n\n" + shots},
        {"role": "user", "content": f"Tables:\n{profile_text}\n\nQuestion: {question}\nPlan:"},
    ]


def sql_messages(question: str, profile_text: str, hint: str | None = None) -> list[dict]:
    user = f"Tables:\n{profile_text}\n\nQuestion: {question}"
    if hint:
        user += f"\n\nNote: an earlier attempt failed: {hint}"
    return [{"role": "system", "content": _SQL_SYSTEM}, {"role": "user", "content": user}]


def choice_messages(state: str, question: str, options: list[str]) -> tuple[list[dict], list[str]]:
    letters = list(string.ascii_uppercase[: len(options)])
    lines = "\n".join(f"{l}. {o}" for l, o in zip(letters, options))
    return [
        {"role": "system", "content": "Answer with a single capital letter and nothing else."},
        {"role": "user", "content": f"{state}\n\n{question}\n\nOptions:\n{lines}\n\nAnswer:"},
    ], letters
