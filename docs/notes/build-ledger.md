# Build ledger (task-by-task record of the build, rulings and review fixes)
Spec: docs/design.md (copy of the approved spec)
Branch: feat/v1, merge base 3e0e3b7 (main)
User 2026-11-28: Decider download + real-model tests go on a shared remote server, in a new folder, NO GPUs (CPU only).

## Pre-flight
| producer -> consumer | interface | finding |
|---|---|---|
| T1 -> T2,T3,T7 | fold, parse_money, parse_date | consistent |
| T3 -> T4 | clean_table calls cluster_variants, action kind variant_merge | consistent |
| T5 -> T6,T7,T11 | Profile/ColumnProfile/Store/QueryResult | consistent |
| T7 -> T11 | normalize_plan returns QueryPlan "with .repairs attribute" | conflict: pydantic models reject ad-hoc attrs |
| T8 -> T9 | DEFAULT_THRESHOLDS lives in reliability.policy, config imports it | consistent (one-way dep) |
| T8 vs T11 | T8 wants lazy tallies/__init__, T11 wants it to export ask/Agent/Answer | conflict |
| T9 -> T10 | MockLLM returns LLMResponse with token_logprobs; LLMError reused by StrandsDecider | consistent after plan fix |
| T10 -> T11 | Decision.p / choice / calibrated | consistent |
| T13 -> T14 | eval gets --limit in T14 | consistent |

Pre-flight: Ruling: QueryPlan gets a field `repairs: list[str] = []` (excluded from the schema text shown to the model) instead of an ad-hoc attribute — pydantic v2 forbids setting unknown attrs — cost if wrong: one extra field in plan JSON dumps.
Pre-flight: Ruling: tallies/__init__.py exports ask/Agent/Answer lazily via module __getattr__ — satisfies both T8 independence and T11 exports — cost if wrong: none at runtime; IDE autocompletion weaker.
Task 1: complete (commits 3e0e3b7..12dfb26, tests: .venv/bin/python -m pytest -q tests → 20 passed in 0.07s)
Task 2: complete (commits 12dfb26..0e3aa43, tests: .venv/bin/python -m pytest -q tests → 27 passed in 2.25s)
Task 3: complete (commits 0e3aa43..f503fea, tests: .venv/bin/python -m pytest -q tests → 44 passed in 2.60s)
Task 4: Ruling: fuzzy variant merge is token-wise (same token count; tokens <4 chars must match exactly; longer tokens need ratio>=90) instead of whole-string ratio>=90 — whole-string ratio merged person names like "Nguyễn Văn An"/"Nguyễn Văn Anh" (ratio 96) — cost if wrong: some real typos in short words stay unmerged. Note: the two name-safety tests were added right after writing _same, not before.
Task 4: complete (commits f503fea..e1525e0, tests: .venv/bin/python -m pytest -q tests → 51 passed in 2.94s)
Task 5: complete (commits e1525e0..af3cbe0, tests: .venv/bin/python -m pytest -q tests → 65 passed in 4.26s)
Task 6: complete (commits af3cbe0..3f2fb7a, tests: .venv/bin/python -m pytest -q tests → 87 passed in 4.02s)
Task 7: Ruling: an unknown `source` is repaired to the table holding the most referenced columns, else PlanNotApplicable — the plan test assumed a single-table profile but the shared fixture has two tables — cost if wrong: none; ambiguous plans go to the SQL fallback.
Task 7: Ruling: value-candidate threshold 60 (plan said WRatio>=70), scored as max(WRatio on folded text, ratio on space-free folded text) — "cafe" vs "ca phe" scores 60/67 — cost if wrong: more weak candidates reach the decider, which can answer "none of these".
Task 7: complete (commits 3f2fb7a..70fb1b7, tests: .venv/bin/python -m pytest -q tests → 100 passed in 6.22s)
Task 0: complete (docs/notes/decider-spike.md; remote server, CPU only). Ruling: answerable threshold default 0.25 and decider state cap 5000 chars — spike: answerable questions scored 0.38-0.59, v1 window 4096 tokens — cost if wrong: more questions pass the gate (caught later by vote/judge) or truncated profiles.
Task 8: Ruling: module B gains `finalize(record, policy)`, the single decision function used by the live pipeline and by `replay` — guarantees replay reproduces live decisions (plan only named replay) — cost if wrong: none.
Task 8: complete (commits c087b81..6608cdf, tests: .venv/bin/python -m pytest -q tests → 112 passed in 5.95s)
Task 9: Ruling: LLMClient.chat gains `temperature: float = 0.0` (SQL samples need diversity; plan signature had none); Settings gains `sql_timeout_s` (10 s) — cost if wrong: none.
Task 9: complete (commits 6608cdf..fd755b9, tests: .venv/bin/python -m pytest -q tests → 127 passed in 7.17s)
Task 10: Ruling: Decider.yes_no takes optional `criteria` (spike: true/false criteria centre the noul scores); FallbackDecider wraps Strands with the LLM decider on any LLMError (spec §5.5 + spike 422 on long states) — cost if wrong: a silent backend switch, recorded in Decision.raw["fallback"].
Task 10: complete (commits fd755b9..4ab94f0, tests: .venv/bin/python -m pytest -q tests → 138 passed in 5.28s)
Task 11: Ruling: decider/gate failures (LLMError) are logged with p=None and skipped (answerable -> proceed, route -> plan, value -> no match, judge -> abstain low_confidence); finalize ignores p=None gates — spec wants abstain-not-crash; cost if wrong: an unreachable decider lets questions through ungated (logged).
Task 11: complete (commits 4ab94f0..8fc7c16, tests: .venv/bin/python -m pytest -q tests → 151 passed in 5.95s)
Task 12: complete (commits 8fc7c16..2c8e03d, tests: .venv/bin/python -m pytest -q tests → 158 passed in 5.78s)
Task 13: Ruling: exact-duplicate rows are dropped only when the table has an id column; otherwise kept and reported as `flag_duplicate` (new action kind) — the cafe example showed identical rows are real repeat sales in till exports (3 sales lost, totals wrong); DataMate's trap was duplicate lines within one order — cost if wrong: a typed-twice row in an id-less sheet stays in the totals (flagged in the report).
Task 13: Ruling: `--limit` / `run_eval(limit=)` added here instead of Task 14 — the eval tests needed it — cost: none.
Task 13: complete (commits 2c8e03d..316c927, tests: .venv/bin/python -m pytest -q tests → 171 passed in 9.32s)
Task 14: Ruling: the route gate offers only "answer" / "clarify" (spec §5.5 listed plan / sql / clarify) — smoke run: the 4B chat-model decider picked "sql" for every plan-shaped question (p 0.73-0.94), skipping the plan path and answering 3/5 wrong; SQL is still reached whenever the plan fails — cost if wrong: questions that need free SQL first try a plan (one extra call).
Task 14: Ruling: smoke runs on the user's server CPU (Ollama 0.40.19, qwen3.5:4b, CUDA_VISIBLE_DEVICES=-1) per the user's instruction, not on the laptop — cost: none.
Task 14: Ruling: test_repairs_synonyms_and_types now expects answer_type "list" (top_k 3 + group_by) — the new name->list repair from the smoke run makes that the right answer.
Task 14 finding (not fixed, no tuning on examples): "how many female customers" passed the answerable gate at p=0.28 vs threshold 0.25 with the LLM decider; the model then counted rows matching a customer name. Thresholds stay uncalibrated defaults.
Task 14: complete (commits 316c927..220de1a, tests: .venv/bin/python -m pytest -q tests → 190 passed in 10.84s)
Task 15: Ruling: no GIF in the README; it shows real CLI output captured from the server run instead — recording needs extra tools (vhs/asciinema) and a terminal session; the plan allowed leaving it out rather than using a placeholder — cost: a less eye-catching README.
Task 15: Ruling: no CI workflow added (spec §7 leaves CI to the builder); test_ui.py's importorskip("gradio") therefore runs only where the ui extra is installed (it ran locally: gradio 6.32.0) — cost: the UI test can silently skip in a bare dev install.
Task 15: packaging check: uv build -> wheel installed in a fresh venv; `tallies inspect examples/shop_vi/data.xlsx` printed drop_subtotal; `import tallies.reliability` loaded only reliability modules; `tallies ui --help` ok.
Task 15: complete (commits 220de1a..000f58d, tests: .venv/bin/python -m pytest -q tests → 190 passed in 10.92s)

## Final review (opus; fable needed usage credits) — verdict "With fixes", 0 Critical, 9 Important
Final: Ruling: re-graded two Minors to Important by effect — date `in` filter missed rows with a time (confident wrong count); docs/architecture.md described the removed plan/sql route — cost if wrong: none.
Final: fixed #1 ffill on "Order Total"/"Mã giảm giá" (token-based id names + values must look like ids) — test_order_total_is_not_forward_filled, test_discount_code_is_not_forward_filled RED→GREEN, suite 217/217
Final: fixed #2 accent-only merges (Hùng/Hưng, bò/bơ) — test_accent_only_differences_do_not_merge[2] RED→GREEN, suite 217/217
Final: fixed #3 join keys on non-id columns — test_join_keys_require_id_columns RED→GREEN, suite 217/217
Final: fixed #4 eq/in on text columns now accent- and case-insensitive in SQL — test_eq_on_free_text_column_folds_accents RED→GREEN, suite 217/217
Final: fixed #5 exceptions escaping ask (bad join object, percent over text/date, malformed server/decider bodies, last-resort internal_error abstention) — test_bad_plans_do_not_raise[3], test_malformed_server_bodies_raise_llmerror[5], test_malformed_decider_answers_raise_llmerror[3], test_unexpected_internal_error_becomes_abstention RED→GREEN, suite 217/217
Final: fixed #6 skipped answerable gate reported confidence 1.0 (now p capped at 0.5, gate_skipped + uncalibrated marks, CLI "(answerability not checked)") — test_skipped_answerable_gate_caps_confidence_and_marks_answer RED→GREEN, suite 217/217
Final: fixed #7 LLM decider turned an unparseable reply into "no" (now LLMError; reads "Yes"/"**A**") — test_llm_decider_unparseable_reply_raises, test_llm_decider_reads_words_and_decorated_letters[3] RED→GREEN, suite 217/217
Final: fixed #8 empty time window silently widened the query (now PlanNotApplicable -> SQL; reverses the Task 14 drop) — test_empty_time_window_is_not_applicable RED→GREEN, suite 217/217
Final: fixed #9 time of day as a day fraction (spec §5.1) — test_time_of_day_fractions_are_coerced RED→GREEN, suite 217/217
Final: fixed (re-graded) date `in` filter casts to DATE — test_date_in_filter_matches_whole_days RED→GREEN (checked against stashed old code), suite 217/217
Final: fixed (re-graded) architecture doc route gate — test_architecture_doc_matches_routes RED→GREEN, suite 217/217
Final: Ruling: removed tests that pinned the old behaviour (test_empty_time_window_is_dropped, test_unparseable_answer_gives_no_choice) — replaced by the review tests above.
Final: minor (deferred): `contains` does not escape % and _ in the value (compile.py:105)
Final: minor (deferred): "$3.50" style prices stay text (parse.py _CURRENCY strips suffixes only)
Final: minor (deferred): month-first date columns (04/13/2026) stay text and the report says nothing
Final: minor (deferred): numeric ids ("001") become numbers and get role measure
Final: minor (deferred): subtotal invariant is checked before duplicate removal (README example shows a MISMATCH caused by an injected duplicate)
Final: minor (deferred): eval counts an llm_error abstention on an unanswerable question as right (plan's scoring rule)
Final: minor (deferred): value gate does not check d.choice is one of the offered options
Final: minor (deferred): profile text does not escape `"` inside column names
Final: minor (deferred): extract_sql takes "select" from prose, keeps a ```duckdb fence word, splits on ';' inside literals
Final: minor (deferred): DuckDB has no memory_limit; a model-written cross join can use most RAM within the 10 s limit
Final: minor (deferred): Session._tried and the UI's single state dict are not safe for concurrent users
Final: minor (deferred): `eval --mode` is not validated; Agent.load skips table-less sheets without telling the user on `ask`
Final: Ruling: reviewer's "declined to judge" items — Python 3.10 and duckdb>=1.1 lower bounds unverified (only 3.12 / duckdb 2.0.1 run): stands as a documented gap, cost: install may fail on 3.10/old duckdb; real Strands accuracy, gradio in a browser: not verifiable here, stated in README/notes; one-to-many join row duplication: inherent to the spec's two-table join, cost: sums over the "one" side can double; no GIF/no CI and the answer/clarify route: accepted.
