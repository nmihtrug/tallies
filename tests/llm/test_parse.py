import pytest

from tallies.llm.parse import ParseError, extract_json, extract_sql


def test_extract_json_from_prose_and_fence():
    assert extract_json('Sure! ```json\n{"a": {"b": 1}}\n``` done') == {"a": {"b": 1}}
    assert extract_json('plan: {"a": "x}y", "b": [1, 2]} thanks') == {"a": "x}y", "b": [1, 2]}


@pytest.mark.parametrize("text", ['{"a": 1', "no json here", "[1, 2]"])
def test_extract_json_errors(text):
    with pytest.raises(ParseError):
        extract_json(text)


def test_extract_sql():
    assert extract_sql("Here:\n```sql\nSELECT 1;\n```") == "SELECT 1"
    assert extract_sql("The query is WITH x AS (SELECT 1) SELECT * FROM x; that's it") == \
        "WITH x AS (SELECT 1) SELECT * FROM x"
    with pytest.raises(ParseError):
        extract_sql("I cannot answer")
