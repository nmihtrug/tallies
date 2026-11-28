# tallies

Ask questions about messy Excel/CSV files with a small LLM running on your own machine.
Every answer comes with the SQL that produced it and the rows it read — or tallies abstains and says why.

(qwen3.5:4b on a CPU, about 13 s; the question asks which item brought in the most money)

```
$ tallies ask examples/shop_vi/data.xlsx "Món nào bán được nhiều tiền nhất?"
Answer: Sinh tố bơ
Confidence: 0.88   path: vote
SQL: SELECT s."Món" AS k0, sum(s."Thành tiền") AS value FROM "data" AS s GROUP BY k0 ORDER BY value DESC NULLS LAST, k0 LIMIT 1
  k0 | value
  Sinh tố bơ | 14 940 000
```

## Why

Spreadsheets that people keep by hand are full of traps: subtotal rows in the middle of the data, a header
on row 3, money typed as `2tr150` or `1.200.000đ`, dates that are half Excel serial numbers and half
`09/04/2026`, the order id written only on the first line of each order, "ca phe sua" next to "Cà phê sữa".
Tools that let a model write pandas code over such a file give confident wrong answers.

tallies takes another route:

- **It cleans first, and tells you what it changed.** `tallies inspect file.xlsx` lists every dropped
  subtotal row, every filled id, every merged spelling, and checks the sheet's own totals against its rows.
- **The model writes a plan, not code.** A small JSON *query plan* (measure, filters, period, grouping,
  comparison) is compiled to SQL by tallies. Small models are better at filling in a form than at writing
  correct code, and the plan uses only generic operations, so it works on any kind of sheet.
- **Agreement before answering.** In `full` mode the plan is written twice (without and with thinking); if
  both give the same result, that is the answer. Otherwise the model writes several SQL queries and they vote.
- **It can say no.** Decision gates ask "can these tables answer this?" and judge split votes. They use
  [Strands Decider](https://github.com/strands-labs/strands-decider), a small *decision model* that returns a
  probability over options instead of text, or the chat model itself.

## Quickstart

Requires Python 3.10+ and [Ollama](https://ollama.com).

```bash
ollama pull qwen3.5:4b
pip install -e .        # from a clone of this repository
tallies inspect examples/shop_vi/data.xlsx
tallies ask examples/shop_vi/data.xlsx "Món nào bán được nhiều tiền nhất?"
```

Any OpenAI-compatible endpoint works: `--base-url`, `--model`, or `TALLIES_BASE_URL` / `TALLIES_MODEL`
(use `TALLIES_THINKING_STYLE=vllm` for vLLM). `--mode full` adds the thinking plan and the SQL vote; it makes
more model calls and is slow on a CPU.

From Python:

```python
import tallies

answer = tallies.ask("sales.xlsx", "What was total revenue in March 2026?")
print(answer.value, answer.confidence)
print(answer.evidence.sql if answer.evidence else answer.reason)
```

A local web UI: `pip install -e ".[ui]"`, then `tallies ui`. Open **LLM endpoint** in the page to point it at
any OpenAI-compatible API (base URL, model, API key, thinking style); a blank key field uses `TALLIES_API_KEY`,
and a typed key is kept in memory only. With reasoning models that think before answering and return no
logprobs (for example a DeepSeek "flash" model behind an OpenAI-style proxy), the gates still work but their
decisions are marked `(uncalibrated)`.

## What `inspect` shows

```
$ tallies inspect examples/shop_vi/data.xlsx
Table data:
  drop_subtotal rows 6, 14, 21, 26, 34, 42, 45, 51, 53, 60 ...: 45 subtotal/total rows
  ffill [Mã đơn] rows 10, 12, 13, 17, 18, 20, 23, 24, 28, 30 ...: continuation rows took the id from the row above
  drop_duplicate rows 8: 1 exact duplicate rows
  coerce [Ngày]: parsed as datetime
  variant_merge [Món] rows 7, 19, 32, 47, 114, 129, 167, 182, 197, 214 ...: 'ca phe sua' -> 'Cà phê sữa'
  coerce [Thành tiền]: parsed as number
  check subtotal row 6 [Thành tiền]: sheet says 85,000, detail rows sum to 85,000 -> ok
  check subtotal row 14 [Thành tiền]: sheet says 840,000, detail rows sum to 980,000 -> MISMATCH
  ...
Table "data" (203 rows)
- "Mã đơn": text, id, e.g. DH005; DH007; DH009
- "Ngày": datetime, time, range 2026-03-01 .. 2026-04-30, e.g. 2026-03-01; 2026-03-02; 2026-03-03
- "Khách": text, category, values: Công ty Hải Âu; Hùng; Lan; Tống Văn Nam; Thảo; Minh
- "Món": text, category, values: Cà phê sữa; Trà đào; Bánh flan; Cà phê đen; Bánh mì; Sinh tố bơ
- "SL": number, measure, range 1 .. 29, e.g. 1; 3; 4
- "Thành tiền": number, measure, range 20000 .. 1305000, e.g. 25000; 60000; 140000
```

## How it works

[docs/architecture.md](docs/architecture.md) has the full flow. In short:
load and clean -> profile -> gate "answerable?" -> gate "clear enough?" -> query plan(s) -> SQL -> vote ->
judge -> answer with evidence, or abstain with `not_answerable`, `needs_clarification`, `low_confidence`,
`no_valid_query` or `llm_error`.

### How sure is it?

The gates compare a probability with a threshold (`Settings.thresholds`: `answerable` 0.25, `judge` 0.5,
`vote_share` 0.6). **These defaults are not calibrated**; they come from a handful of hand examples
([docs/notes/decider-spike.md](docs/notes/decider-spike.md)). When the chat model's endpoint returns no
logprobs, its gate decisions carry no real probability and the CLI marks the answer `(uncalibrated)`.
A small model can still answer when it should not: in the smoke run, "how many female customers?" (the data
has no gender) passed the gate at 0.28 and the model guessed names; the answer came back with confidence
0.28, not as an abstention ([docs/notes/smoke-run.md](docs/notes/smoke-run.md)).

## Optional: a decision model for the gates

```bash
pip install git+https://github.com/strands-labs/strands-decider
strands-decider serve StrandsAgents/strands-decider-2B-qwen3.5-v1-2610 --port 8000
tallies ask file.xlsx "..." --decider-url http://localhost:8000
```

It was tried once on a CPU-only server ([notes](docs/notes/decider-spike.md)): picking a column or a stored
value worked well, "answerable?" separated the cases but with low scores, and each call took about 5 s.
On CPU the library loads the v1 2B model in float32 (about 7 GiB of RAM). If the decider is down or a prompt
is too long for its 4096-token window, tallies asks the chat model instead and records that in the log.

## The reliability layer on its own

`tallies.reliability` (vote, cascade, abstain policy, JSONL log, `finalize`, `replay`) imports nothing
else from tallies. [examples/reliability_demo.py](examples/reliability_demo.py) uses it to route support
tickets: three sampled labels vote, a split vote goes to a judge, low confidence goes to a human, and the
logged decisions are replayed under a stricter policy without calling any model.

## Evaluate it yourself

This README has **no benchmark numbers**. The repo ships four small example datasets (Vietnamese shop
sales, an English café till export with a two-row header, a Vietnamese room-rental ledger as CSV, a
two-sheet staff-hours workbook), each a dirty file with 10-14 questions whose gold answers are computed in
code; two per dataset are unanswerable on purpose.

```bash
tallies eval examples/ --log runs/eval.jsonl
```

It prints right / wrong / abstained per question and `score = (right - wrong) / n`; answering an
unanswerable question counts as wrong. The examples were used while fixing prompt and parsing bugs, so they
are a check that things work, not a fair held-out measure. `python examples/build_examples.py` regenerates
them. Notes from the one real-model run: [docs/notes/smoke-run.md](docs/notes/smoke-run.md).

## Development

```bash
uv venv && uv pip install -e ".[dev,ui]"
pytest
```

Design (Vietnamese): [docs/design.md](docs/design.md). Implementation plan: [docs/plan.md](docs/plan.md).

## License

Apache-2.0.
