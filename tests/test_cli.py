import json

import pytest
from typer.testing import CliRunner

from tallies import cli
from tallies.decide import LLMDecider
from tallies.llm.client import LLMError, MockLLM
from tallies.pipeline import Agent

runner = CliRunner()


@pytest.fixture
def book(make_xlsx):
    return make_xlsx([["Món", "Tiền"], ["Cà phê", "35k"], ["Trà", "30k"], ["TỔNG", 65000]], sheet="Ban hang")


def _agent_with(llm):
    return lambda settings, log_path: Agent(settings, llm, LLMDecider(llm), log_path)


def test_inspect_prints_report(book):
    r = runner.invoke(cli.app, ["inspect", str(book)])
    assert r.exit_code == 0, r.output
    assert "drop_subtotal" in r.output and "Món" in r.output


def test_inspect_json(book):
    r = runner.invoke(cli.app, ["inspect", str(book), "--json"])
    d = json.loads(r.output)
    assert d["tables"][0]["report"]["actions"][0]["kind"] in ("drop_subtotal", "coerce")
    assert d["profile"]


def test_inspect_title_only_sheet_exit_2(make_xlsx):
    p = make_xlsx([["BÁO CÁO THÁNG"]], sheet="Bia")
    r = runner.invoke(cli.app, ["inspect", str(p)])
    assert r.exit_code == 2 and "Bia" in r.output and "Traceback" not in r.output


def test_missing_file_exit_2(tmp_path):
    r = runner.invoke(cli.app, ["inspect", str(tmp_path / "nope.xlsx")])
    assert r.exit_code == 2 and "Traceback" not in r.output


def test_ask_json(book, monkeypatch):
    plan = {"source": "book", "measure": {"agg": "sum", "column": "Tiền"}, "answer_type": "number"}

    def run(messages, thinking):
        if messages[0]["content"].startswith("Answer with a single capital letter"):
            return "A"
        return json.dumps(plan)
    monkeypatch.setattr(cli, "_agent_factory", _agent_with(MockLLM(run)))
    r = runner.invoke(cli.app, ["ask", str(book), "Tổng tiền?", "--json"])
    assert r.exit_code == 0, r.output
    d = json.loads(r.output)
    assert d["value"] == 65000 and d["abstained"] is False and "sum" in d["evidence"]["sql"].lower()


def test_ask_human_output_marks_uncalibrated(book, monkeypatch):
    plan = {"source": "book", "measure": {"agg": "count"}, "answer_type": "number"}

    def run(messages, thinking):
        if messages[0]["content"].startswith("Answer with a single capital letter"):
            return "A"
        return json.dumps(plan)
    monkeypatch.setattr(cli, "_agent_factory", _agent_with(MockLLM(run)))
    r = runner.invoke(cli.app, ["ask", str(book), "Bao nhiêu dòng?"])
    assert r.exit_code == 0 and "Answer: 2" in r.output and "uncalibrated" in r.output and "SELECT" in r.output


def test_ask_llm_unreachable_prints_abstain(book, monkeypatch):
    monkeypatch.setattr(cli, "_agent_factory", _agent_with(MockLLM(lambda m, t: LLMError("refused"))))
    r = runner.invoke(cli.app, ["ask", str(book), "Tổng tiền?"])
    assert r.exit_code == 0 and "Abstained: llm_error" in r.output


def test_eval_command_prints_score(tmp_path, monkeypatch):
    from tests.test_eval import _agent, _dataset

    d = _dataset(tmp_path)
    monkeypatch.setattr(cli, "_agent_factory", lambda settings, log_path: _agent())
    r = runner.invoke(cli.app, ["eval", str(d), "--limit", "3"])
    assert r.exit_code == 0, r.output
    assert "n=3" in r.output and "score" in r.output and "t2" in r.output
