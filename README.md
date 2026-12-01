# tallies

[![CI](https://github.com/nmihtrug/tallies/actions/workflows/ci.yml/badge.svg)](https://github.com/nmihtrug/tallies/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

**Ask your spreadsheets anything, and get answers you can check, even from a small local model.**

tallies answers questions about messy, hand-kept Excel and CSV files. Each answer comes with the SQL that
produced it and the rows it read. It works with any OpenAI-compatible model: Ollama, vLLM or a hosted API.
Ask in English or Vietnamese.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/accuracy-lift-dark.svg">
  <img alt="Qwen3.5-9B goes from 23% to 92% accuracy with tallies; Claude Opus 5.5 goes from 65% to 100%" src="docs/assets/accuracy-lift-light.svg" width="760">
</picture>

A 9B open model writing SQL straight over a messy sheet gets **23%** of the questions right. With tallies,
the same model gets **92%**, close to Claude Opus 5.5 with tallies at 100%. Even Opus reaches only 65% on its
own.

## Quick start

```bash
git clone https://github.com/nmihtrug/tallies.git
cd tallies
pip install -e .
ollama pull qwen3.5:4b            # or point tallies at any OpenAI-compatible endpoint
tallies ask examples/cafe_en/data.xlsx "Which item sold the most units?"
```

```python
>>> import tallies
>>> a = tallies.ask("examples/cafe_en/data.xlsx", "Which item sold the most units?")
>>> a.value
'Latte'
>>> a.evidence.sql
'SELECT s."Item" AS k0, sum(s."Qty") AS value FROM "data" AS s GROUP BY k0 ORDER BY value DESC NULLS LAST, k0 LIMIT 1'
>>> tallies.ask("examples/cafe_en/data.xlsx", "Which barista made the most sales?").reason
'not_answerable'
```

## Why tallies

- **Built for real spreadsheets.** tallies handles the traps found in sheets people keep by hand:

  - a header on row 3, or a header split over two merged rows;
  - subtotal rows in the middle of the data;
  - money typed as `2tr150`, `35k` or `1.200.000đ`;
  - Excel serial dates mixed with `09/04/2026`;
  - an order id written only on the first line of each order;
  - "ca phe sua" next to "Cà phê sữa".

  The file is cleaned automatically, and `tallies inspect` lists every change and checks the sheet's own
  totals.
- **Small models, big accuracy.** The model fills in a short JSON query plan instead of writing code, and
  tallies compiles the plan into SQL. Filling in a form is something even a small model does well.
- **Shows its work.** Every answer carries its SQL and the rows behind it, so you can verify it in seconds.
- **Says "I don't know".** When the data cannot answer, because a column is missing or the period lies outside
  the file, tallies says so instead of making up a number.
- **Agrees before answering.** In `full` mode two independent plans have to agree. When they do not,
  several SQL queries vote.
- **Safe by design.** Generated SQL runs read-only in a sandboxed DuckDB with file access disabled and a time
  limit. Model output never runs as Python.
- **Private.** With a local model, your data never leaves your machine.

## Works with the model you already use

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/accuracy-all-dark.svg">
  <img alt="Accuracy with tallies: Opus, Sonnet and GLM 100%, DeepSeek V4.1 Flash 98%, GPT-5.5 96%, Qwen3.5-9B 92%, Haiku 92%, Qwen3.5-4B 81%" src="docs/assets/accuracy-all-light.svg" width="760">
</picture>

This is accuracy on the 48 questions in [`examples/`](examples), four deliberately messy files in English and
Vietnamese. Details are in [docs/model-comparison.md](docs/model-comparison.md).

## Three ways to use it

**Command line**

```bash
tallies inspect examples/shop_vi/data.xlsx          # see how the file was cleaned; no model needed
tallies ask examples/shop_vi/data.xlsx "Món nào bán được nhiều tiền nhất?"
tallies ask sales.csv "What was revenue in March 2026?" --mode full --json
tallies eval examples/                              # run the example question sets
```

**Python**

```python
import tallies

answer = tallies.ask("sales.xlsx", "What was total revenue in March 2026?")
print(answer.value)
print(answer.evidence.sql if answer.evidence else answer.reason)
```

**Web UI**

```bash
pip install -e ".[ui]"
tallies ui
```

In the web UI you can:

- upload a file and read its cleaning report;
- ask questions;
- use the **LLM endpoint** panel to point the page at any OpenAI-compatible API by base URL, model, API key
  and thinking style. A key typed there is kept in memory only.

## Configuration

| Setting | CLI flag | Environment variable | Default |
|---|---|---|---|
| Endpoint | `--base-url` | `TALLIES_BASE_URL` | `http://localhost:11434/v1` |
| Model | `--model` | `TALLIES_MODEL` | `qwen3.5:4b` |
| API key | | `TALLIES_API_KEY` | none |
| Thinking switch | | `TALLIES_THINKING_STYLE` (`ollama`, `vllm`, `none`) | `ollama` |
| Decision model server | `--decider-url` | `TALLIES_DECIDER_URL` | none (use the chat model) |
| Mode | `--mode` | `TALLIES_MODE` (`fast`, `full`) | `fast` |

Use `none` as the thinking style for hosted APIs that do not accept Ollama's or vLLM's thinking switch.

## How it works

```
file ─► clean + report ─► profile ─┐
question ─► gate: answerable? ── no ──► abstain (not_answerable)
                │ yes
                ▼
        query plan (JSON) ─► compile ─► DuckDB ─┐   full mode: a second plan with thinking;
                │ plan does not fit              │   if both agree ─► answer (consensus)
                ▼                                ▼
        SQL samples ─► DuckDB ─► vote ─► judge if split ─► answer + SQL + rows, or abstain
```

[docs/architecture.md](docs/architecture.md) walks through each stage, and [docs/design.md](docs/design.md)
explains the choices behind them.

## Bonus: a reliability layer for any LLM task

`tallies.reliability` does not depend on the rest of tallies. It provides:

- voting;
- cascades;
- an abstain policy;
- a JSONL run log, with `finalize` and `replay`.

You can use it for any task where a model gives several candidate answers.
[examples/reliability_demo.py](examples/reliability_demo.py) uses it to route support tickets:

- three sampled labels vote;
- a split vote goes to a judge;
- an answer with low confidence goes to a human;
- the logged decisions are replayed under a stricter policy without calling the model again.

## Project layout

```
src/tallies/
  load/          read files, find headers, clean, cleaning report
  profile.py     column types and roles, value lists, join keys
  plan/          query plan schema, repairs for small-model mistakes, SQL compiler
  store.py       read-only, time-limited DuckDB
  llm/           OpenAI-compatible client, prompts, JSON/SQL extraction
  decide/        decision gates: Strands Decider or the chat model
  reliability/   vote, cascade, abstain policy, run log, replay
  pipeline.py    Agent / Session.ask
  cli.py, ui/    command line and web UI
```

## Development

```bash
pip install -e ".[dev,ui]"
pytest
```

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Background

tallies grew out of my entry in the Zalo AI Challenge 2026 (DataMate track), where small open models had to
answer questions over hand-kept shop spreadsheets. Two ideas did most of the work there: writing a query plan
instead of code, and checking that independent plans agree. tallies rebuilds both from scratch as a general
tool, with no competition code or data.

If tallies saves you time, a star helps other people find it.

## License

[Apache-2.0](LICENSE)
