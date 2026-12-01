# Changelog

## Unreleased

- A date `range` from a month start to the first of a later month now excludes the end day, as models mean
  it (`2026-02-01` to `2026-03-01` is February).
- A `group_by` column that repeats the `time_bucket` column is dropped, so "which month" groups by month.
- A plan with `group_by` and no measure lists the groups instead of failing.
- `tallies eval` accepts a one-item list for a single-value answer.
- The answerable gate asks "Can this question be answered using only these tables?" without yes/no criteria,
  which separates the example questions much better with Strands Decider.
- With `--decider-url`, the answer-or-clarify gate stays with the chat model; Strands Decider flagged most
  clear questions as needing clarification.
- README: accuracy charts for eight models, with and without tallies.

## 0.1.0 - 2026-11-28

First release.

- Loader for messy Excel/CSV/Parquet files with a cleaning report: header detection (including two-row
  merged headers), subtotal rows, id fill-down, duplicates, money and date parsing, time of day, spelling
  variants.
- Generic JSON query plan compiled to parameterised DuckDB SQL, with repairs for common small-model mistakes
  and automatic joins on detected id keys.
- Fast and full modes: plan cascade, SQL samples, weighted vote.
- Decision gates through Strands Decider or the chat model (logprobs when available).
- `tallies.reliability`: vote, cascade, abstain policy, JSONL run log, replay.
- CLI (`ask`, `inspect`, `eval`, `ui`), Python API, Gradio web UI with a configurable LLM endpoint.
- Four example datasets with gold answers.
