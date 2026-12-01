# Model comparison

The README charts come from the 48 questions in [examples/](../examples): 40 answerable, and 8 that the data
cannot answer, either because the concept is missing or because the period lies outside the file.
**Accuracy** is the share of questions answered correctly, where correctly declining an unanswerable question
also counts as correct. Charts are drawn by [assets/charts.py](assets/charts.py).

## With and without tallies

| Model | Model writes SQL on the raw file | With tallies (fast) | With tallies (full) |
|---|---|---|---|
| Qwen3.5-9B | 11 / 48 (23%) | 44 / 48 (92%) | 45 / 48 (94%) |
| Claude Opus 5.5 | 31 / 48 (65%) | 48 / 48 (100%) | 48 / 48 (100%) |

How the "raw file" baseline works:
- The file is read with pandas defaults, with every sheet loaded into DuckDB.
- The model is shown the schema and 5 sample rows, then writes one SQL query, or answers UNANSWERABLE.
- There is no cleaning, query plan, gates or vote.
- A query that fails to run counts as a refusal. That is generous to the baseline, because on an
  unanswerable question a refusal counts as correct.

Where the baseline went wrong:
- **Qwen3.5-9B:** 25 of its queries did not run. It used `Unnamed: 1` columns left by a header that is not on
  row 1, mixed numbers with money stored as text, or left a column name with spaces unquoted.
- **Opus:** its queries ran, but on dirty data:
  - It summed subtotal rows, so it reported 1054 where the answer was 527.
  - It parsed `2tr150`-style money wrongly.
  - It answered 3 questions that the data cannot answer.

## Every model with tallies (fast mode)

| Model | Accuracy | Wrong | Declined an answerable question |
|---|---|---|---|
| Claude Opus 5.5 | 48 / 48 | 0 | 0 |
| Claude Sonnet 4.6 | 48 / 48 | 0 | 0 |
| GLM-5.3 | 48 / 48 | 0 | 0 |
| DeepSeek V4.1 Flash | 47 / 48 | 0 | 1 |
| GPT-5.5 | 46 / 48 | 2 | 0 |
| Qwen3.5-9B | 44 / 48 | 4 | 0 |
| Claude Haiku 4.5 | 44 / 48 | 1 | 3 |
| Qwen3.5-4B | 39 / 48 | 7 | 2 |

The Qwen3.5-9B and Claude Haiku 4.5 rows are from the current code. The other rows were run one day earlier, before three fixes:
- a date `range` ending on the first of a month now excludes that day;
- a `group_by` column that repeats the `time_bucket` column is dropped;
- a plan with `group_by` but no measure now lists the groups.

These fixes only remove failure modes. GPT-5.5's two wrong answers were the `group_by` case. Replaying its
two logged plans through the current code gives the right month.

## Remaining failures

- **Qwen3.5-9B:**
  - It computed card / cash instead of card / total.
  - It returned staff ids instead of names after a join.
  - It grouped by room instead of by month.
  - It counted order lines instead of orders.
- **Qwen3.5-4B:** it answered one unanswerable question, and returned customers where the question asked for
  items.
- **Claude Haiku 4.5:**
  - Its declines come from its own answer-or-clarify gate. The endpoint returns no logprobs, so that gate
    is a hard yes or no, and it varies from run to run on the same questions. Three runs declined 10, 0 and
    3 questions.
- **Full mode behind a Cloudflare quick tunnel:** 5 thinking calls failed with HTTP 524. The tunnel closes any
  response that takes longer than 100 s, and responses are not streamed.

These questions were used while building tallies. Read the numbers as a comparison of models on one
pipeline, not as an independent benchmark.
