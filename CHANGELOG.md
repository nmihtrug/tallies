# Changelog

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
