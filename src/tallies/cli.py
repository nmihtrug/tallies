"""Command line: tallies ask | inspect | eval | ui."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import typer

from tallies.config import Settings
from tallies.load.clean import NoTableError, clean_table
from tallies.load.read import read_file
from tallies.pipeline import Agent
from tallies.profile import build_profile, render_profile
from tallies.types import Answer, to_jsonable

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="Ask questions about messy spreadsheets; answers come with SQL evidence or an abstention.")


def _agent_factory(settings: Settings, log_path: Optional[Path]) -> Agent:
    return Agent(settings, log_path=log_path)


def _fail(msg: str) -> None:
    typer.echo(f"Error: {msg}", err=True)
    raise typer.Exit(2)


def _fmt(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return f"{int(v):,}".replace(",", " ") if abs(v) >= 10000 else str(int(v))
    if isinstance(v, list):
        return ", ".join(_fmt(x) for x in v)
    return str(to_jsonable(v))


def _print_answer(a: Answer) -> None:
    final = a.steps[-1].detail if a.steps else {}
    if a.abstained:
        typer.echo(f"Abstained: {a.reason}")
    else:
        typer.echo(f"Answer: {_fmt(a.value)}")
    note = " (answerability not checked)" if final.get("gate_skipped") else (
        " (uncalibrated)" if final.get("uncalibrated") else "")
    typer.echo(f"Confidence: {a.confidence:.2f}{note}   path: {final.get('path')}")
    if a.evidence:
        typer.echo(f"SQL: {a.evidence.sql}")
        if a.evidence.rows:
            typer.echo("  " + " | ".join(a.evidence.columns))
            for row in a.evidence.rows[:10]:
                typer.echo("  " + " | ".join(_fmt(v) for v in row))


@app.command()
def ask(
    file: Path = typer.Argument(..., help="xlsx, csv or parquet file"),
    question: str = typer.Argument(..., help="question in English or Vietnamese"),
    mode: Optional[str] = typer.Option(None, help="fast (default) or full"),
    as_json: bool = typer.Option(False, "--json", help="print the answer as JSON"),
    model: Optional[str] = typer.Option(None, help="model name on the endpoint"),
    base_url: Optional[str] = typer.Option(None, help="OpenAI-compatible endpoint, e.g. http://localhost:11434/v1"),
    decider_url: Optional[str] = typer.Option(None, help="Strands Decider server URL (optional)"),
    log: Optional[Path] = typer.Option(None, help="append a JSONL log record here"),
) -> None:
    """Answer one question about FILE."""
    if mode not in (None, "fast", "full"):
        _fail("--mode must be fast or full")
    settings = Settings.from_env(model=model, base_url=base_url, decider_url=decider_url)
    try:
        session = _agent_factory(settings, log).load(file)
    except (NoTableError, ValueError, FileNotFoundError) as e:
        _fail(str(e))
    a = session.ask(question, mode=mode)
    if as_json:
        typer.echo(json.dumps(a.to_dict(), ensure_ascii=False, indent=2))
    else:
        _print_answer(a)


@app.command()
def inspect(
    file: Path = typer.Argument(..., help="xlsx, csv or parquet file"),
    as_json: bool = typer.Option(False, "--json", help="print as JSON"),
) -> None:
    """Show how FILE was cleaned and what the tables look like. Needs no model."""
    try:
        raws = read_file(file)
    except (ValueError, FileNotFoundError) as e:
        _fail(str(e))
    tables, reports, errors = {}, [], []
    for raw in raws:
        try:
            df, rep = clean_table(raw)
        except NoTableError as e:
            errors.append(str(e))
            continue
        tables[raw.name] = df
        reports.append(rep)
    if not tables:
        _fail("; ".join(errors) or "no tables found")
    profile = build_profile(tables)
    if as_json:
        out = {"tables": [{"name": r.table, "report": r.to_dict()} for r in reports], "skipped": errors,
               "profile": render_profile(profile)}
        typer.echo(json.dumps(to_jsonable(out), ensure_ascii=False, indent=2))
        return
    for e in errors:
        typer.echo(f"Skipped {e}")
    for r in reports:
        typer.echo(r.to_text())
    typer.echo("")
    typer.echo(render_profile(profile))


def main() -> None:  # pragma: no cover
    app()


@app.command("eval")
def eval_cmd(
    folder: Path = typer.Argument(..., help="a dataset folder (data file + questions.jsonl) or a parent of several"),
    mode: str = typer.Option("fast", help="fast or full"),
    log: Optional[Path] = typer.Option(None, help="write one JSONL record per question here"),
    limit: Optional[int] = typer.Option(None, help="stop after this many questions"),
    model: Optional[str] = typer.Option(None),
    base_url: Optional[str] = typer.Option(None),
    decider_url: Optional[str] = typer.Option(None),
) -> None:
    """Run every question in FOLDER and count right / wrong / abstained. No numbers are published by the repo."""
    from tallies.eval import run_eval

    settings = Settings.from_env(model=model, base_url=base_url, decider_url=decider_url)
    try:
        rep = run_eval(folder, _agent_factory(settings, None), mode=mode, log_path=log, limit=limit)
    except (NoTableError, ValueError, FileNotFoundError) as e:
        _fail(str(e))
    for r in rep.per_question:
        shown = "-" if r["value"] is None else _fmt(r["value"])
        typer.echo(f"{r['id']:<14} {r['outcome']:<8} got {shown:<24} gold {_fmt(r['gold'])}"
                   + (f"  ({r['reason']})" if r["reason"] else ""))
    typer.echo(f"\nn={rep.n} right={rep.right} wrong={rep.wrong} abstained={rep.abstained} "
               f"score=(right-wrong)/n={rep.score:.3f}")


@app.command()
def ui(port: int = typer.Option(7860, help="local port")) -> None:
    """Start the local web UI (needs: pip install tallies[ui])."""
    try:
        from tallies.ui.app import build_ui
    except ImportError:
        _fail("the web UI needs gradio: pip install 'tallies[ui]'")
    build_ui().launch(server_name="127.0.0.1", server_port=port)
