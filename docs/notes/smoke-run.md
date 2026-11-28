# Real-model smoke runs (Task 14, 2026-11-28)

Purpose: check that prompts, parsing and the pipeline work with a real small model. Not a benchmark: the
example questions were looked at while fixing bugs, so these counts are not a held-out measure and are not
quoted in the README.

## Setup

- Host: shared 16-core x86 server, **CPU only** (`CUDA_VISIBLE_DEVICES=-1`, Ollama log: `inference compute id=cpu`).
- Ollama 0.40.19 (release tarball, no install), model `qwen3.5:4b` (3.3 GB), one request at a time.
- tallies from this repo, `mode=fast`, gates on the chat model (`LLMDecider`, Ollama returned logprobs, so
  gate probabilities were calibrated in the softmax sense). No Strands Decider in these runs (RAM).

## Runs and what each one found

| run | questions | right / wrong / abstained | wall time | found |
|---|---|---|---|---|
| fast 1 | shop_vi 1-5 | 2 / 3 / 0 | 72 s | the route gate sent every question to free SQL; SQL path guessed "number" for a "which item" question |
| fast 2 | shop_vi 1-5 | 4 / 1 / 0 | 78 s | after fixes: plan path used; "how many orders" counted lines (89 vs 44) |
| full | cafe_en 1-3 | 3 / 0 / 0 | 173 s | one plan missing `answer_type`; one SQL sample used 2026-02-29 (DuckDB error), outvoted |
| fast 3 | shop_vi all 14 | 11 / 3 / 0 | 203 s | grouped "which day" returned the sum, not the day (code bug); `name` with top_k 3 |
| fast 4 | all 48 | 33 / 14 / 1 | 657 s | 4 plan failures: 3 missing joins to a column in another sheet, 1 empty time window; a prompt rule added in run 3 made the model use count_distinct on non-id columns |
| fast 5 | all 48 | 40 / 7 / 1 | 624 s | 0 call errors; 3 plan failures, all model format errors, recovered by SQL |
| fast 6 | all 48, after the final-review fixes | 39 / 7 / 2 | 644 s | 0 call, gate or internal errors; "which day had the most revenue" now abstains: its plan had an empty time window, which is no longer dropped silently (it could widen a dated question), and the SQL fallback failed |

Median model call: ~9.4 s on this CPU (p95 ~13 s); a fast-mode question takes ~13 s.

## Fixes made from these runs (each with a regression test)

- Route gate now decides only answer vs clarify (`ROUTES`); SQL is used when the plan fails.
- SQL results shaped (label, value) are read as a name; a failed plan's `answer_type` is passed to SQL.
- Missing `answer_type` is inferred from the plan shape; `name` with `top_k > 1` becomes `list`.
- Grouped `date` answers return the group key (the day), not the measure.
- A plan that uses columns of another sheet gets the join added when a join key was detected.
- An empty time window is dropped.
- Prompt: count rules narrowed to "count_distinct only on an id column; sum a quantity column for units".
- The run log now keeps every attempt with its value, SQL and error.

## Error classes in the last run (48 questions)

| class | count | cause | status |
|---|---|---|---|
| model call errors | 0 | - | - |
| plan not applicable | 3 | model wrote `count_distinct` with no column; an unknown `agg` for a lookup question ("who rents room P102"); no `measure` for an unanswerable question | SQL fallback ran for each; no code fix |
| SQL errors | 0 | - | - |
| wrong answers | 7 | model semantics: counted rows instead of distinct orders, chose a ratio of card/cash instead of card/total, grouped by date instead of month, used ids instead of names, invented a list of female names | model limits at 4B; not tuned further on these examples |
| false abstain | 1 | answerable gate gave 0.15 to "which month collected the most" | threshold left uncalibrated |

A real failure worth knowing: asked "Có bao nhiêu khách hàng nữ?" (how many female customers; the data has
no gender), the answerable gate gave 0.28, just above the 0.25 default, and the model's SQL guessed which
names are female:

```
Answer: 3
Confidence: 0.28   path: vote
SQL: SELECT COUNT(DISTINCT "Khách") ... WHERE "Khách" IN ('Lan', 'Thảo', 'Minh')
```

The low confidence is visible, but the answer is not an abstention. Raising the threshold on the strength of
one example would be tuning on the examples; it stays a known weakness until thresholds are calibrated on
data the examples did not shape.
