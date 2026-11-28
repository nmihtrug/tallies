from tallies.llm.prompts import choice_messages, plan_messages, sql_messages
from tallies.plan.schema import OPS
from tallies.text import fold


def test_plan_prompt_lists_every_op_and_no_competition_text():
    msgs = plan_messages("Doanh thu tháng 3?", 'Table "sales" (6 rows)')
    text = "\n".join(m["content"] for m in msgs)
    for vals in OPS.values():
        for v in vals:
            assert v in text
    assert "zalo" not in fold(text)
    assert msgs[-1]["role"] == "user" and "Doanh thu tháng 3?" in msgs[-1]["content"]


def test_sql_prompt_includes_hint():
    msgs = sql_messages("q", "profile", hint="unknown column 'x'")
    assert "unknown column 'x'" in msgs[-1]["content"] and "DuckDB" in msgs[0]["content"]


def test_choice_prompt_letters():
    msgs, letters = choice_messages("state", "Which?", ["alpha", "beta", "gamma"])
    assert letters == ["A", "B", "C"]
    assert "A. alpha" in msgs[-1]["content"] and "C. gamma" in msgs[-1]["content"]


def test_plan_prompt_says_how_to_count_things_spanning_rows():
    text = plan_messages("q", "p")[0]["content"]
    assert "count_distinct" in text and "id column" in text


def test_plan_prompt_says_quantity_questions_sum_the_quantity_column():
    text = plan_messages("q", "p")[0]["content"]
    assert "quantity column" in text


def test_plan_prompt_limits_count_distinct_to_id_columns():
    text = plan_messages("q", "p")[0]["content"]
    assert "count_distinct only on an id column" in text
