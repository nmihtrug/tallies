# Design notes

Why tallies is built the way it is. [architecture.md](architecture.md) describes the flow; this page
describes the decisions behind it.

## Goals

- Answer questions about hand-kept spreadsheets (Excel, CSV, Parquet) in English or Vietnamese.
- Run on a laptop with a small local model (4-9B) through any OpenAI-compatible endpoint; no paid API needed.
- Make every answer checkable: show the SQL and the rows it read, and say what the loader changed.
- Abstain with a reason when the data cannot answer, rather than return a confident guess.
- Keep the reliability machinery (voting, cascades, abstention, replay) usable outside spreadsheets.

## Non-goals

- Charts, dashboards, or database connectors: files only, loaded into an in-memory DuckDB.
- Multi-turn conversation with memory.
- An agent that explores the data step by step with tools. Decision models judge outcomes well but choose
  actions poorly ([arXiv 2611.17167](https://arxiv.org/abs/2611.17167)), and a small model is slow at
  long tool loops.

## Decisions

### The model writes a query plan, not code

The model fills in a JSON plan with a fixed set of generic operations: `count`, `count_distinct`, `sum`,
`avg`, `min`, `max`, `ratio`; filters `eq`, `in`, `contains`, `range`, `is_null`; a time window (absolute or
relative to the latest date in the data); grouping, time buckets, top-k; and a period comparison. tallies
validates the plan against the real columns and values, repairs common format mistakes, and compiles it to
parameterised SQL.

- Small models fill in a form much more reliably than they write correct code.
- Every identifier is quoted and every literal is a parameter, so odd column names (`order`, `Thành tiền`,
  `a"b`) work and nothing from the question is spliced into SQL text.
- No operation is specific to an industry. An earlier version of this idea used shop-specific intents and
  failed on new kinds of sheets; a test now fails if words like "debt" or "inventory" enter the catalogue.
- Questions the plan cannot express fall back to model-written SQL, which runs read-only.

### Agreement before answering

In `full` mode the plan is written twice, without and with thinking. If both run and give the same
normalised result, that is the answer and no SQL samples are drawn. Otherwise K SQL queries are sampled and
all candidates vote, the thinking plan weighing 1.5. In practice, agreement between the two plans was a
strong signal that the answer was right. `fast` mode (the default) writes one plan and samples SQL only
when the plan fails, because a thinking call on a CPU can take minutes.

### Decision gates

Four places need a yes/no or a choice among known options:

1. **Answerable?** Can these tables answer the question at all (missing concept, period outside the data)?
2. **Clear enough?** Answer, or ask the user to clarify.
3. **Which stored value?** A filter value from the question that matches no stored value exactly is mapped to
   one of the nearest stored values, or to "none of these".
4. **Judge.** When the vote is split, pick among the top answers, each shown with its SQL and result rows.

They go through one `Decider` interface with two backends: a decision model such as Strands Decider, which
returns calibrated probabilities over the options, or the chat model answering with a single letter, with
probabilities taken from token logprobs when the endpoint provides them. A first version also let the gate
route questions straight to SQL; a 4B model chose that route for nearly every question, so the gate now
only decides between answering and asking for clarification.

### Cleaning with a report

The loader handles headers that are not on row 1 or span two rows, subtotal rows anywhere (without mistaking
"Tống" or "Công tắc" for "tổng" and "cộng"), money such as `2tr150` and `1.200.000đ`, Excel serial dates and
day fractions, day-first date strings, continuation rows that omit the order id, exact duplicates, and
spelling variants. Every change is recorded with its source rows, and subtotal rows are checked against the
rows above them. Two rules keep it from damaging data:

- Exact duplicate rows are dropped only when the table has an id column. A till export without ids can have
  two identical real sales, so those rows are kept and flagged.
- Spellings are merged only when one is the unaccented form of the other or a long word has a typo.
  "Hùng" and "Hưng" are different people.

### Errors become abstentions

`Session.ask` never raises. Model or endpoint failures, malformed plans, SQL errors and unexpected
exceptions all end as an abstention with a reason (`llm_error`, `no_valid_query`, `internal_error`). When a
gate cannot be evaluated, the question still goes ahead, but the confidence is capped at 0.5 and the answer
is marked.

### Logs you can replay

Each question writes one JSON line: every model call, gate decision with its probability, candidate answer
and the final decision. `tallies.reliability.replay` recomputes the final decisions from a log under a
different threshold policy without calling any model, so thresholds can be studied offline.

## Alternatives considered

| Approach | Why not the main path |
|---|---|
| Model writes SQL directly, then vote | Simple and general, but small models' free SQL is often wrong in quiet ways; kept as the fallback |
| Tool-using agent that explores the data | Popular, but slow with small models and hard to make reliable; decision models are weak as actors |
| Domain-specific intents (sales, debt, stock) | Very accurate on known sheets, breaks on new kinds of sheets |

## Open work

- Calibrate the gate thresholds on data that did not shape the prompts.
- Month-first date columns, `$` prices and numeric ids are not recognised yet.
- DuckDB has no memory limit set; a pathological query can use a lot of RAM within the time limit.
