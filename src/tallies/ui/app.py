"""A small local web UI: upload a spreadsheet, see how it was cleaned, ask questions. Needs `pip install tallies[ui]`.

The LLM endpoint (base URL, model, API key, thinking style) can be set in the form; blank fields fall back to
the TALLIES_* environment variables. The key is only held in memory and never written to logs.
"""

from __future__ import annotations

from typing import Callable

import gradio as gr

from tallies.config import Settings
from tallies.load.clean import NoTableError
from tallies.pipeline import Agent, Session
from tallies.profile import render_profile

THINKING_STYLES = ["ollama", "vllm", "none"]


class UIState:
    """The UI's logic without gradio: one loaded spreadsheet, re-pointed at whatever endpoint the form names."""

    def __init__(self, agent_factory: Callable[[Settings], Agent], base: Settings):
        self.make_agent = agent_factory
        self.base = base
        self.session: Session | None = None

    def _settings(self, base_url: str, model: str, api_key: str, thinking_style: str) -> Settings:
        return self.base.with_endpoint(base_url, model, api_key, thinking_style)

    def load(self, path: str | None, base_url: str, model: str, api_key: str, thinking_style: str):
        if not path:
            return "", "Upload an .xlsx, .csv or .parquet file."
        try:
            self.session = self.make_agent(self._settings(base_url, model, api_key, thinking_style)).load(path)
        except (NoTableError, ValueError) as e:
            return "", f"Could not read the file: {e}"
        report = "\n\n".join(r.to_text() for r in self.session.reports) or "no changes"
        return report, render_profile(self.session.profile)

    def ask(self, question: str, mode: str, base_url: str, model: str, api_key: str, thinking_style: str):
        if self.session is None:
            return "Load a spreadsheet first.", ""
        settings = self._settings(base_url, model, api_key, thinking_style)
        if settings != self.session.agent.settings:
            self.session.agent = self.make_agent(settings)
        a = self.session.ask(question, mode=mode)
        final = a.steps[-1].detail if a.steps else {}
        head = f"Abstained: {a.reason}" if a.abstained else f"{a.value}"
        note = " (answerability not checked)" if final.get("gate_skipped") else (
            " (uncalibrated)" if final.get("uncalibrated") else "")
        head += f"\n\nconfidence {a.confidence:.2f}{note} · path {final.get('path')} · model {settings.model}"
        ev = ""
        if a.evidence:
            rows = "\n".join(" | ".join(str(v) for v in r) for r in a.evidence.rows[:20])
            ev = f"{a.evidence.sql}\n\n{' | '.join(a.evidence.columns)}\n{rows}"
        return head, ev


def build_ui(agent_factory: Callable[[Settings], Agent] | None = None) -> gr.Blocks:
    base = Settings.from_env()
    st = UIState(agent_factory or (lambda s: Agent(s)), base)

    with gr.Blocks(title="tallies") as ui:
        gr.Markdown("## tallies\nAnswers come with the SQL that produced them, or an abstention with a reason.")
        with gr.Accordion("LLM endpoint (any OpenAI-compatible API)", open=False):
            with gr.Row():
                base_url = gr.Textbox(label="LLM base URL", value=base.base_url,
                                      placeholder="http://localhost:11434/v1 or https://api.example.com/v1")
                model = gr.Textbox(label="Model", value=base.model)
            with gr.Row():
                api_key = gr.Textbox(label="API key", type="password", value="",
                                     placeholder="leave empty to use TALLIES_API_KEY (kept in memory only)")
                style = gr.Dropdown(THINKING_STYLES, value=base.thinking_style, label="Thinking style",
                                    info="ollama: Ollama; vllm: vLLM chat_template_kwargs; none: other APIs")
        endpoint = [base_url, model, api_key, style]
        with gr.Row():
            file = gr.File(label="Spreadsheet", type="filepath", file_types=[".xlsx", ".csv", ".parquet"])
            profile = gr.Textbox(label="Tables", lines=12)
        report = gr.Textbox(label="Cleaning report", lines=8)
        with gr.Row():
            question = gr.Textbox(label="Question", placeholder="e.g. Doanh thu tháng 3/2026 là bao nhiêu?")
            mode = gr.Radio(["fast", "full"], value="fast", label="Mode")
        go = gr.Button("Ask")
        answer = gr.Textbox(label="Answer", lines=3)
        evidence = gr.Textbox(label="Evidence (SQL and rows)", lines=10)
        file.change(st.load, inputs=[file, *endpoint], outputs=[report, profile])
        go.click(st.ask, inputs=[question, mode, *endpoint], outputs=[answer, evidence])
        question.submit(st.ask, inputs=[question, mode, *endpoint], outputs=[answer, evidence])
    return ui
