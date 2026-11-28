import typing

from tallies.plan import schema
from tallies.text import fold

BANNED = {"debt", "stock", "inventory", "salary", "payroll", "ton kho", "cong no", "luong"}


def _literals(model) -> set[str]:
    out = set()
    for f in model.model_fields.values():
        stack = [f.annotation]
        while stack:
            t = stack.pop()
            if typing.get_origin(t) is typing.Literal:
                out.update(str(a) for a in typing.get_args(t))
            else:
                stack.extend(typing.get_args(t))
    return out


def test_no_domain_words_in_ops_or_schema():
    words = {str(v) for vals in schema.OPS.values() for v in vals}
    for m in (schema.Filter, schema.RelativePeriod, schema.Measure, schema.Compare, schema.QueryPlan):
        words |= _literals(m)
    folded = {fold(w) for w in words}
    assert not (folded & BANNED)
    assert not any(b in f.split() for f in folded for b in BANNED)
