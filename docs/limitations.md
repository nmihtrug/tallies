# Known limitations

What goes wrong today, from runs with real models (a 4B model through Ollama on a CPU, and a hosted DeepSeek
model) on the example datasets.

## Wrong answers from a small model

The pipeline catches format mistakes, but not every misreading of the question. With a 4B model:

- **Counting the wrong thing.** "How many orders in April?" counted order lines instead of distinct orders.
- **Wrong denominator.** "What share of revenue was paid by card?" became card / cash instead of
  card / (cash + card). The plan language cannot sum two columns, and the SQL fallback did not either.
- **Wrong grain.** "Which month had the highest card revenue?" grouped by day.
- **Ids instead of names.** "Top 2 staff by hours" returned staff ids rather than names.
- **Answering what it should refuse.** "How many female customers?" (the data has no gender) passed the
  answerable gate at 0.28, just above the 0.25 default, and the model guessed female names. The answer came
  back with confidence 0.28 instead of an abstention.

A larger hosted model handled the same questions better (it refused the last one), but its endpoint returned
no logprobs, so its gate decisions were marked uncalibrated.

## Found in the model comparison

From [model-comparison.md](model-comparison.md):

- **Long thinking calls behind a Cloudflare quick tunnel fail with HTTP 524** after 100 s, because responses
  are not streamed.
- **A date `range` ending on the first of a month excludes that day.** A model writes February as
  `2026-02-01` to `2026-03-01`, so this rule matches what it means. A range that really should include the 1st
  of the next month loses that day.

## Gates and confidence

- Default thresholds are not calibrated on real data.
- Without logprobs from the endpoint, gate decisions are all-or-nothing and the answer shows `(uncalibrated)`.
- If a gate fails (endpoint down, malformed reply), the question goes ahead with confidence capped at 0.5 and
  the answer is marked `(answerability not checked)`.

## Loader

- Month-first dates (`04/13/2026`) stay as text.
- `$3.50`-style prices stay as text; Vietnamese and plain number formats are parsed.
- Numeric ids such as `001` become numbers and are treated as measures.
- Subtotal rows are checked before duplicates are removed, so a duplicated line shows up as a subtotal
  mismatch in the report even though the cleaned data is right.

## Runtime

- On a CPU, a fast-mode question takes about 10-20 s with a 4B model; full mode takes several times longer.
- DuckDB has no memory limit; a model-written cross join can use a lot of RAM within the 10 s time limit.
- The web UI keeps one session for everyone who opens it; it is meant for local, single-user use.
- Only Python 3.12 with DuckDB 2.0 has been run by hand; CI covers 3.10 to 3.12.
