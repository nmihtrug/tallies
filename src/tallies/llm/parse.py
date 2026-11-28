"""Pull a JSON object or one SQL statement out of model text."""

from __future__ import annotations

import json
import re

_FENCE = re.compile(r"```(?:json|sql)?\s*(.*?)```", re.S | re.I)
_SQL_START = re.compile(r"\b(SELECT|WITH)\b", re.I)


class ParseError(Exception):
    pass


def extract_json(text: str) -> dict:
    """First balanced {...} object in the text (fences and prose allowed around it)."""
    for chunk in [m.group(1) for m in _FENCE.finditer(text)] + [text]:
        start = chunk.find("{")
        while start != -1:
            try:
                obj, _ = json.JSONDecoder().raw_decode(chunk, start)
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                pass
            start = chunk.find("{", start + 1)
    raise ParseError("no JSON object found in the model output")


def extract_sql(text: str) -> str:
    """The SQL inside a ```sql fence, else the first SELECT/WITH statement in the text."""
    fenced = [m.group(1).strip() for m in _FENCE.finditer(text) if _SQL_START.search(m.group(1))]
    if fenced:
        sql = fenced[0]
    else:
        m = _SQL_START.search(text)
        if not m:
            raise ParseError("no SQL statement found in the model output")
        sql = text[m.start():]
        sql = sql.split(";")[0]
    return sql.strip().rstrip(";").strip()
