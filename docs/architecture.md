# How tallies answers a question

```
file ──► load: read sheets, find headers, drop subtotal rows, fill order ids, parse money/dates,
              merge spelling variants ──► cleaning report (every change, with source rows)
                  │
                  ▼
           profile: column types, roles (time / measure / category / id), value lists, join keys
                  │
question ──► gate "answerable?" (decider, yes/no) ──── no ──► abstain: not_answerable
                  │ yes
                  ▼
           gate "route" (decider: answer / clarify) ── clarify ──► abstain: needs_clarification
                  │ answer
                  ▼
           query plan, no thinking ─┐            full mode: also a plan WITH thinking;
           (JSON, generic ops only) │            both run and agree ──► answer (consensus)
                  │ normalise, resolve values (decider picks among stored values)
                  │ compile to SQL ──► DuckDB (read-only, time-limited)
                  ▼
           plan failed, or full mode without consensus:
           K SQL samples written by the model ──► DuckDB
                  │
                  ▼
           vote over normalised results (the thinking plan weighs 1.5)
                  │ split?
                  ▼
           gate "judge" (decider picks among the top answers, shown with their SQL and rows)
                  │
                  ▼
           answer + evidence (SQL and rows) + confidence, or abstain: low_confidence / no_valid_query / llm_error
```

## Pieces

| Module | Job |
|---|---|
| `load/` | `read_file` -> `detect_header` -> `clean_table` (subtotals, duplicates, id fill, coercion, variants) -> `CleaningReport` |
| `profile.py` | `build_profile`, `render_profile` (bounded text for prompts and decider states) |
| `store.py` | DuckDB with external access off and configuration locked; one `SELECT`/`WITH` statement per call; timeout |
| `plan/` | `QueryPlan` schema (generic ops only), `normalize_plan` (repairs small-model mistakes), `compile_plan` |
| `llm/` | OpenAI-compatible client (Ollama, vLLM, others), JSON/SQL extraction, prompts |
| `decide/` | `Decider` protocol: Strands Decider over HTTP, or the chat model with logprobs; `FallbackDecider` |
| `reliability/` | vote, cascade, abstain policy, JSONL run log, `finalize` and `replay`; imports nothing else from tallies |
| `pipeline.py` | `Agent`, `Session.ask`, the flow above; one log record per question |
| `eval.py` | right / wrong / abstained over folders of questions with gold answers |

## Rules the design keeps

- The model never runs code. Plans are compiled by tallies; free SQL from the model is only ever executed
  read-only, one statement, with a time limit.
- Plan operations are generic (count, sum, filter, group, period, compare...). Nothing in them is specific
  to an industry; a test fails if words like "debt" or "inventory" appear in the op catalogue.
- Every decision is logged with its probability. `replay` recomputes the final answers from a log under a
  different policy without calling any model, so thresholds can be studied offline.
- Gate thresholds are defaults, not calibrated values. The probabilities from the chat-model decider are only
  calibrated when the endpoint returns logprobs; the CLI marks answers that used an uncalibrated gate.
