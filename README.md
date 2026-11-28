# tallies

[![CI](https://github.com/nmihtrug/tallies/actions/workflows/ci.yml/badge.svg)](https://github.com/nmihtrug/tallies/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)

**Ask questions about messy spreadsheets with a small LLM, and get answers you can check.**
Every answer comes with the SQL that produced it and the rows it read. When the data cannot answer the
question, tallies says so instead of guessing.

```console
$ tallies ask examples/cafe_en/data.xlsx "Which item sold the most units?"
Answer: Latte
Confidence: 1.00 (uncalibrated)   path: vote
SQL: SELECT s."Item" AS k0, sum(s."Qty") AS value FROM "data" AS s GROUP BY k0 ORDER BY value DESC NULLS LAST, k0 LIMIT 1
  k0 | value
  Latte | 93

$ tallies ask examples/cafe_en/data.xlsx "Which barista made the most sales?"
Abstained: not_answerable
Confidence: 0.00 (uncalibrated)   path: gate
```

Questions work in English and Vietnamese, with or without accents.

## Why

Spreadsheets that people keep by hand are full of traps: subtotal rows in the middle of the data, a header
on row 3, money typed as `2tr150` or `1.200.000đ`, dates that are half Excel serial numbers and half
`09/04/2026`, an order id written only on the first line of each order, "ca phe sua" next to "Cà phê sữa".
Letting a model write pandas code over such a file tends to produce confident wrong answers.

tallies takes a different route:

- **Clean first, and report every change.** `tallies inspect` lists each dropped subtotal row, filled-in id,
  merged spelling and parsed column, and checks the sheet's own totals against its rows.
- **The model writes a plan, not code.** It fills in a small JSON *query plan* (measure, filters, period,
  grouping, comparison) that tallies compiles to SQL. Small models are better at filling in a form than at
  writing correct code, and the plan only has generic operations, so it works on any kind of sheet.
- **Agree before answering.** In `full` mode the plan is written twice, with and without thinking. If both
  give the same result, that is the answer; otherwise several SQL queries are sampled and they vote.
- **Know when to say no.** Decision gates ask whether the tables can answer the question and judge split
  votes, using either a small [decision model](docs/decision-model.md) or the chat model itself.
- **Read-only, sandboxed SQL.** Generated SQL runs in DuckDB with file access disabled, one `SELECT` per call
  and a time limit. Model output is never executed as Python.

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/nmihtrug/tallies.git
cd tallies
pip install -e .            # add ".[ui]" for the web UI
```

tallies talks to any OpenAI-compatible chat endpoint. The default is a local [Ollama](https://ollama.com):

```bash
ollama pull qwen3.5:4b
```

## Usage

### Command line

```bash
tallies inspect examples/shop_vi/data.xlsx          # how the file was cleaned; needs no model
tallies ask examples/shop_vi/data.xlsx "Món nào bán được nhiều tiền nhất?"
tallies ask sales.csv "What was revenue in March 2026?" --mode full --json
tallies eval examples/                              # run the example question sets
```

### Python

```python
import tallies

answer = tallies.ask("sales.xlsx", "What was total revenue in March 2026?")
print(answer.value, answer.confidence)
print(answer.evidence.sql if answer.evidence else answer.reason)
```

### Web UI

```bash
pip install -e ".[ui]"
tallies ui
```

Upload a file, read the cleaning report, and ask questions. The **LLM endpoint** panel points the page at
any OpenAI-compatible API (base URL, model, API key, thinking style). A key typed there stays in memory only.

### Configuration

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

The answer reports one of these abstain reasons: `not_answerable`, `needs_clarification`, `low_confidence`,
`no_valid_query`, `llm_error`. [docs/architecture.md](docs/architecture.md) walks through each stage, and
[docs/design.md](docs/design.md) explains the choices behind them.

### How much to trust the confidence

Gates compare a probability with a threshold (`answerable` 0.25, `judge` 0.5, `vote_share` 0.6). The defaults
are not calibrated. When the endpoint returns no token logprobs, a gate decision has no real probability and
the answer is marked `(uncalibrated)`, as in the examples above. See
[docs/limitations.md](docs/limitations.md) for the failure cases seen so far.

## The reliability layer on its own

`tallies.reliability` (vote, cascade, abstain policy, JSONL run log, `finalize`, `replay`) imports nothing
else from tallies and works for any task with several candidate answers.
[examples/reliability_demo.py](examples/reliability_demo.py) routes support tickets with it: three sampled
labels vote, a split vote goes to a judge, low confidence goes to a human, and the logged decisions are
replayed under a stricter policy without calling a model.

## Example datasets

[`examples/`](examples) holds four dirty files with questions whose gold answers are computed in code, two of
them unanswerable on purpose per dataset. See [examples/README.md](examples/README.md).

```bash
tallies eval examples/ --log runs/eval.jsonl
```

`eval` prints right / wrong / abstained per question and `(right - wrong) / n`. Answering an unanswerable
question counts as wrong. These sets are small and were used during development, so treat them as a check
that a model and endpoint work end to end, not as a benchmark.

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

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Background

The ideas come from my entry in the Zalo AI Challenge 2026 (DataMate track), where small open models had to
answer questions over hand-kept shop spreadsheets. The plan-instead-of-code approach and the plan/SQL agreement check carried
most of that work; tallies rebuilds them from scratch as a general tool, without any competition code or data.

## License

[Apache-2.0](LICENSE)
