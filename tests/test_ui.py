import json

import pytest

gr = pytest.importorskip("gradio")

from tallies.config import Settings  # noqa: E402
from tallies.decide import MockDecider  # noqa: E402
from tallies.decide.base import Decision  # noqa: E402
from tallies.llm.client import MockLLM  # noqa: E402
from tallies.pipeline import Agent  # noqa: E402


def test_ui_builds_blocks():
    from tallies.ui.app import build_ui

    ui = build_ui()
    assert isinstance(ui, gr.Blocks)
    comps = {getattr(c, "label", None): c for c in ui.blocks.values()}
    assert {"Spreadsheet", "Question", "Answer", "Evidence (SQL and rows)", "Cleaning report",
            "LLM base URL", "Model", "API key", "Thinking style"} <= set(comps)
    assert comps["API key"].type == "password" and comps["API key"].value in ("", None)


def test_ask_uses_the_endpoint_typed_in_the_form(make_xlsx):
    from tallies.ui.app import UIState

    seen = []
    plan = {"source": "book", "measure": {"agg": "count"}, "answer_type": "number"}

    def factory(settings: Settings) -> Agent:
        seen.append(settings)
        dec = MockDecider(lambda k, s, q, o: Decision("yes" if k == "yes_no" else o[0], 0.9, {}, True))
        return Agent(settings, MockLLM(lambda m, t: json.dumps(plan)), dec)

    ui = UIState(factory, Settings(base_url="http://localhost:11434/v1", model="local"))
    path = make_xlsx([["Món", "Tiền"], ["a", 1], ["b", 2]])
    report, profile = ui.load(str(path), "", "", "", "ollama")
    assert "book" in profile
    head, evidence = ui.ask("Bao nhiêu dòng?", "fast", "https://api.example/v1", "remote-m", "sk-test", "none")
    assert head.startswith("2") and "SELECT" in evidence
    last = seen[-1]
    assert (last.base_url, last.model, last.api_key, last.thinking_style) == (
        "https://api.example/v1", "remote-m", "sk-test", "none")
    assert "sk-test" not in head + evidence


def test_ask_before_load_says_so():
    from tallies.ui.app import UIState

    ui = UIState(lambda s: Agent(s, MockLLM([]), MockDecider(lambda *a: None)), Settings())
    assert ui.ask("q", "fast", "", "", "", "ollama")[0] == "Load a spreadsheet first."
