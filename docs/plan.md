# tallies Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `tallies`, a pip-installable Python tool that answers natural-language questions (English/Vietnamese) over messy Excel/CSV files with a small local LLM. It answers with SQL evidence, or abstains with a reason.

**Architecture:**
- A loader cleans messy sheets into DuckDB tables, and writes a cleaning report.
- The LLM writes a generic JSON *query plan*, which a compiler turns into SQL.
- A cascade (plan no-think vs plan think) plus an SQL-sample vote picks the answer.
- Decision gates (Strands Decider, or an LLM-logprob fallback) decide: answerability, column/value mapping, routing, and judging split votes.
- The reliability layer (`tallies.reliability`) is self-contained and usable on its own.

**Tech Stack:** Python ≥3.10, DuckDB, pandas, openpyxl, pydantic v2, httpx, rapidfuzz, typer, pytest. Optional extras: `ui` (gradio), `decider` (Strands Decider client deps, fixed by Task 0).

**Spec:** `docs/design.md` (Vietnamese; the approved design, copied into the repo by Task 1).

**Repo location:** a new git repository. All paths below are relative to its root.

## Global Constraints

- Python `>=3.10`; license Apache-2.0; code, comments, README in English. Questions are accepted in English and Vietnamese.
- No paid API is called during the build. Tests use `MockLLM` / `MockDecider`. The only real-model run is Task 14 (local Ollama, user's laptop, after the user's OK).
- The only code ever executed from model output is SQL. It must be read-only (`SELECT`/`WITH` only, external access disabled) and time-limited. Python from the model is never executed.
- The plan DSL contains only generic operations (spec §5.3). No industry words (debt, stock, inventory, salary, công nợ, tồn kho…) in plan ops or prompts' op catalogue. A test enforces this (Task 6).
- `ask` defaults to `mode="fast"`. `mode="full"` runs the cascade. Defaults: `K_FULL=3`, `K_FAST=1`, `PLAN_THINK_WEIGHT=1.5`.
- Decider is optional. Without it, `LLMDecider` (logprob fallback) is used. Gate thresholds are config defaults, documented as **uncalibrated**.
- Unanswerable means exactly: (a) the data has no column/value for the asked concept, or (b) the asked period lies outside the data's dates. A question the DSL cannot express but SQL can is answerable.
- Eval score = (right − wrong) / n. An abstain is neither right nor wrong, except on unanswerable gold, where abstaining is right and answering is wrong.
- README makes no accuracy or score claims; it points to `tallies eval`.
- No Zalo competition data, questions or answers anywhere in the repo.
- No `TODO`/placeholder bodies, `pytest.skip`, or `xfail` left at task end.

## Review Focus

1. **Vietnamese without diacritics in questions** ("doanh thu thang 3 cua Cafe Sua"): matching columns and values must fold accents and `đ→d`. Expected: same answer as the accented question. Test goes to Task 7.
2. **Files with no usable table** (empty sheet, only a title, every row a subtotal): expected `NoTableError` with the sheet name, and the CLI prints it, not a traceback. Test goes to Task 3.
3. **Malformed LLM output or endpoint down** (prose around JSON, truncated JSON, connection refused): expected `Answer(abstained=True, reason="llm_error" or "no_valid_query")`, not an exception. Test goes to Task 11.
4. **Awkward column names** (spaces, Vietnamese letters, duplicates, `order`, `select`, quotes): the compiled SQL must quote identifiers and still run. Test goes to Task 6.
5. **Day-first dates** ("09/04/2026" means 9 April; mixed with Excel serials in one column): expected parse is day-first by default. Test goes to Task 2.

---

### Task 0: Strands Decider spike (throwaway, no tests)

**Files:**
- Create: `docs/notes/decider-spike.md`

**Steps:**

- [ ] **Step 1: Ask the user before downloading anything.**
  - Model: StrandsAgents v1 Qwen3.5-2B, ~4.5 GB. The laptop has 27 GB free on /home.
  - Package: from `github.com/strands-labs/strands-decider`.
  - If the user declines, write "skipped by user" in the notes file, and set `StrandsDecider` to out of scope for Task 10 (only its HTTP client is built and tested with a mock server).
- [ ] **Step 2: Install into a scratch venv outside the repo, start the server, and call each question type once.**
  - Start: `strands-decider serve <model> --port 8000`.
  - POST `/v1/systemone` with one `noul`, one `choice` (3 options) and one `score` question, with English and Vietnamese `state`.
- [ ] **Step 3: Record the findings in `docs/notes/decider-spike.md`:**
  - exact request/response JSON, copied verbatim;
  - pip install name;
  - max context that worked;
  - CPU latency per call;
  - whether Vietnamese answers looked sane (3 hand examples).
- [ ] **Step 4: Commit the notes** (after Task 1 has created the repo; until then keep the note in the scratch folder).

### Task 1: Repo scaffold, shared types, text folding, value parsers

**Files:**
- Create:
  - `pyproject.toml`
  - `LICENSE`
  - `README.md` (stub: one paragraph, filled in Task 15)
  - `.gitignore`
  - `docs/design.md` (copy of the spec)
  - `src/tallies/__init__.py`
  - `src/tallies/types.py`
  - `src/tallies/text.py`
  - `src/tallies/load/__init__.py`
  - `src/tallies/load/parse.py`
- Test:
  - `tests/test_text.py`
  - `tests/load/test_parse.py`

**Interfaces — produces:**
- `types.py`:
  - `Evidence(sql: str, columns: list[str], rows: list[tuple])` — at most 20 rows.
  - `Step(name: str, detail: dict)`
  - `Answer(question: str, value: Any, answer_type: str, abstained: bool, reason: str | None, confidence: float, evidence: Evidence | None, steps: list[Step])`
  - All are dataclasses. `Answer.to_dict() -> dict` must be JSON-serialisable: datetimes as ISO strings.
- `text.py`:
  - `fold(s: str) -> str`: NFKD, strip combining marks, `đ/Đ→d`, lowercase, collapse whitespace.
  - `tokens(s: str) -> list[str]`
- `load/parse.py`:
  - `parse_money(x: Any) -> float | None`
  - `parse_date(x: Any, dayfirst: bool = True) -> datetime | None`. Handles Excel serials 20000–80000, `datetime`/`date`, and strings.
  - `parse_number(x: Any) -> float | None`

**Steps:**

- [ ] **Step 1: Scaffold the repo.**
  - `git init`.
  - Package `src/tallies`.
  - Dependencies in `pyproject.toml`: `duckdb>=1.1`, `pandas>=2.1`, `openpyxl>=3.1`, `pydantic>=2.6`, `httpx>=0.27`, `rapidfuzz>=3.6`, `typer>=0.12`.
  - Extras: `dev = ["pytest>=8"]`, `ui = ["gradio>=4"]`, `decider = []` (Task 0/10 fill it).
  - Console script `tallies = "tallies.cli:app"`.
  - Venv: `uv venv && uv pip install -e ".[dev]"`.
- [ ] **Step 2: Write failing tests.**

```python
def test_fold():
    assert fold("  Tổng  Đơn ") == "tong don"
    assert fold("Cà phê sữa") == "ca phe sua"

@pytest.mark.parametrize("raw,expected", [
    ("2tr150", 2_150_000), ("2tr", 2_000_000), ("1.5tr", 1_500_000),
    ("1.200.000đ", 1_200_000), ("1,200,000", 1_200_000), ("150k", 150_000),
    ("1,2k", 1_200), ("12.5", 12.5), (35000, 35000), ("", None), ("abc", None),
])
def test_parse_money(raw, expected): assert parse_money(raw) == expected

def test_parse_date_dayfirst_and_serial():
    assert parse_date("09/04/2026") == datetime(2026, 4, 9)
    assert parse_date(45000) == datetime(2023, 3, 15)
    assert parse_date("2026-04-09") == datetime(2026, 4, 9)
    assert parse_date("hello") is None
```

- [ ] **Step 3: Run `pytest tests/test_text.py tests/load/test_parse.py -v`.** Expected: FAIL (import errors).
- [ ] **Step 4: Implement the signatures above.**
  - Money rule: `tr`/`triệu` = ×1e6, with the digits after `tr` as thousands (`2tr150` → 2 150 000).
  - `k`/`nghìn`/`ngàn` = ×1e3.
  - A `.` or `,` followed by exactly 3 digits is a thousands separator; otherwise it is a decimal point.
- [ ] **Step 5: Run the tests.** Expected: PASS.
- [ ] **Step 6: Commit** `feat: scaffold, types, text folding, value parsers`.

### Task 2: Reading files and detecting headers

**Files:**
- Create: `src/tallies/load/read.py`, `src/tallies/load/header.py`
- Test: `tests/load/test_read_header.py`
- Fixtures: built in code with openpyxl inside `tests/conftest.py` (`make_xlsx(tmp_path, rows, merges=None, sheet="S")`).

**Interfaces — produces:**
- `RawTable(name: str, sheet: str, cells: list[list[Any]])` (dataclass in `read.py`). `name` = file stem, plus `_<sheet>` when there are several sheets. Merged cells are filled with the top-left value.
- `read_file(path: str | Path) -> list[RawTable]`. Handles `.xlsx` (openpyxl, `data_only=True`), `.csv` (pandas `dtype=str`, `header=None`) and `.parquet`.
- `HeaderInfo(start_row: int, n_rows: int, names: list[str])`
- `detect_header(cells: list[list[Any]]) -> HeaderInfo`

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - `test_header_not_on_first_row`: rows = title row, blank row, then the header `["Ngày","Khách","Món","Thành tiền"]`. Expected `start_row == 2`.
  - `test_two_row_header`: row 0 has a merged `"Payment"` over columns 2–3; row 1 is `["Date","Name","Cash","Transfer"]`. Expected names `["Date","Name","Payment / Cash","Payment / Transfer"]`.
  - `test_duplicate_and_blank_names`: `["A","A",None]` → `["A","A_2","column_3"]`.
  - `test_mixed_serial_and_dayfirst_dates_column` (Review Focus 5): a column holding `45000` and `"09/04/2026"` → both parse via `parse_date` in Task 3's coercion. Assert here only that `read_file` keeps the raw values unchanged.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Header row = the first row among the first 20 where ≥60% of the non-empty cells are non-numeric strings, and the next row has ≥50% non-empty cells.
  - It is a two-row header when the row below is also ≥60% strings and the row above has merged or blank cells over it. Names are then joined as `"Parent / Child"`.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: file reader and header detection`.

### Task 3: Cleaning (subtotal rows, duplicates, continuation rows, type coercion) and the cleaning report

**Files:**
- Create: `src/tallies/load/clean.py`, `src/tallies/load/report.py`
- Test: `tests/load/test_clean.py`

**Interfaces:**
- Consumes: `RawTable`, `detect_header`, `parse_money`, `parse_date`, `fold`.
- Produces:
  - `CleaningAction(kind: Literal["drop_empty","drop_subtotal","drop_duplicate","ffill","coerce","variant_merge"], column: str | None, rows: list[int], detail: str)`. `rows` are 0-based source row indexes.
  - `CleaningReport(table: str, actions: list[CleaningAction], invariants: list[dict])`, with `.to_text() -> str` and `.to_dict() -> dict`.
  - `is_subtotal_row(values: list[Any]) -> bool`
  - `clean_table(raw: RawTable) -> tuple[pd.DataFrame, CleaningReport]`. Columns are typed `float64`, `datetime64[ns]` or `object` (str).
  - `NoTableError(sheet: str, why: str)` (Exception).

**Steps:**

- [ ] **Step 1: Write failing tests.**

```python
@pytest.mark.parametrize("row,expected", [
    (["TỔNG NGÀY 09/04", None, None, 1_500_000], True),
    ([None, "tổng 01/05", None, 900_000], True),
    (["Total", None, None, 42], True),
    (["Subtotal:", "", "", 10], True),
    (["DH01", "Tống Văn Minh", "Cà phê", 35_000], False),   # surname folds to "tong"
    (["DH02", "Lan", "Công tắc điện", 120_000], False),     # product folds to "cong"
])
def test_is_subtotal_row(row, expected): assert is_subtotal_row(row) is expected
```

  - `test_clean_drops_subtotals_and_checks_invariant`: 4 detail rows plus 1 `"TỔNG"` row whose amount equals their sum. Expected: df has 4 rows; report has one `drop_subtotal` action; `invariants[0]["ok"] is True`.
  - `test_exact_duplicates_dropped_and_logged`: expected one `drop_duplicate` action with the row index.
  - `test_ffill_order_id_not_datetime`: order-id column blank on continuation lines → filled. A `Giờ` datetime column repeated on every line is never in an `ffill` action.
  - `test_money_and_date_coercion`: a column `["2tr150","150k","1.200.000đ"]` → float64; a column `[45000, "09/04/2026"]` → datetime64 with values `2023-03-15`, `2026-04-09`.
  - `test_no_table_error` (Review Focus 2): a sheet with only a title, and a sheet whose every row is a subtotal → `NoTableError` mentioning the sheet name.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `is_subtotal_row`: true when a text cell matches, on the *original* lowercased text, `^(tổng|tong cong|cộng|total|subtotal|grand total)\b` and is followed by end-of-string, `:`, a date, a number, or a word from {ngày, tháng, day, month}; **and** the row has at most half of its cells non-empty.
  - Order-id column = a text column whose folded name contains one of `ma don|ma hd|so don|order|invoice|id|mã`. Forward-fill it only on rows that have other non-empty cells.
  - Coerce a column to number or datetime when ≥80% of its non-empty cells parse.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: cleaning with subtotal, duplicate, ffill, coercion and report`.

### Task 4: Spelling-variant merge

**Files:**
- Create: `src/tallies/load/variants.py`
- Modify: `src/tallies/load/clean.py` (call it last; add `variant_merge` actions)
- Test: `tests/load/test_variants.py`

**Interfaces — produces:** `cluster_variants(values: list[str], threshold: int = 90) -> dict[str, str]`. Maps variant → canonical, where canonical is the most frequent spelling. Only applied to text columns with ≤500 distinct values.

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - `["Cà phê sữa","ca phe sua","Cà phê  sữa","Cafe sữa đá"]` → the first three map to `"Cà phê sữa"`; `"Cafe sữa đá"` is untouched.
  - `["Size 1","Size 2"]` → `{}`: digits differ, so never merge.
  - `["Bánh mì","Bánh bao"]` → `{}`.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.** Use rapidfuzz `fuzz.ratio` on `fold()` values. Use union-find over pairs ≥ threshold whose digit sequences are equal.
- [ ] **Step 4: Run the tests (plus `tests/load`).** Expected: PASS.
- [ ] **Step 5: Commit** `feat: spelling variant merge`.

### Task 5: Data profile and the DuckDB store

**Files:**
- Create: `src/tallies/profile.py`, `src/tallies/store.py`
- Test: `tests/test_profile.py`, `tests/test_store.py`

**Interfaces — produces:**
- `ColumnProfile(name: str, dtype: Literal["number","datetime","text"], role: Literal["time","measure","category","id","text"], n_distinct: int, n_null: int, min: Any, max: Any, samples: list[str], values: list[str] | None)`. `values` is set only for category columns (≤200 distinct).
- `TableProfile(name: str, n_rows: int, columns: list[ColumnProfile])`
- `Profile(tables: list[TableProfile], join_keys: list[tuple[str, str, str, str]])`. Each join key is `(table_a, col_a, table_b, col_b)`, detected as: same folded name, role id, and value overlap ≥0.5.
- `Profile.column(table: str, col: str) -> ColumnProfile`, `Profile.max_date() -> datetime | None`.
- `build_profile(tables: dict[str, pd.DataFrame]) -> Profile`
- `render_profile(p: Profile, max_chars: int = 6000) -> str`. Truncate value lists first, then samples.
- `QueryResult(columns: list[str], rows: list[tuple])`
- `SQLError(Exception)`
- `Store.from_frames(tables: dict[str, pd.DataFrame]) -> Store`
- `Store.run(sql: str, params: list | None = None, timeout_s: float = 10.0, max_rows: int = 1000) -> QueryResult`

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - The profile marks a datetime column as `time`, a float money column as `measure`, a text column with 5 distinct values as `category` (with `values`), and an order-id column as `id`.
  - `render_profile` on a 300-column table stays ≤ `max_chars`.
  - `Store.run("SELECT 1")` returns `[(1,)]`.
  - `Store.run("DROP TABLE t")` and `"SELECT * FROM read_csv('x')"` raise `SQLError`.
  - A query `SELECT count(*) FROM range(1e12)` with `timeout_s=0.5` raises `SQLError` with "timeout" in the message.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - In-memory DuckDB with `SET enable_external_access=false`; register the frames as tables.
  - Reject any SQL whose first keyword is not `SELECT`/`WITH`, or that contains `;` before the end.
  - Timeout via `threading.Timer(timeout_s, con.interrupt)`.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: data profile and read-only DuckDB store`.

### Task 6: Query plan schema and compiler

**Files:**
- Create: `src/tallies/plan/__init__.py`, `src/tallies/plan/schema.py`, `src/tallies/plan/compile.py`
- Test: `tests/plan/test_compile.py`, `tests/plan/test_no_domain_ops.py`

**Interfaces — produces (pydantic v2 models in `schema.py`):**

```python
class Filter(BaseModel):
    column: str; op: Literal["eq","in","contains","range","is_null"]
    value: Any = None; values: list[Any] | None = None; low: Any = None; high: Any = None
class RelativePeriod(BaseModel):
    unit: Literal["day","week","month","quarter","year"]; offset: int   # 0 = latest period in data, -1 = previous
class TimeWindow(BaseModel):
    column: str; start: date | None = None; end: date | None = None      # [start, end)
    relative: RelativePeriod | None = None
class Measure(BaseModel):
    agg: Literal["count","count_distinct","sum","avg","min","max","ratio"]
    column: str | None = None; filters: list[Filter] = []
    numerator: "Measure | None" = None; denominator: "Measure | None" = None
class Join(BaseModel): table: str; left_on: str; right_on: str
class Compare(BaseModel): base: TimeWindow; output: Literal["diff","pct"]
class QueryPlan(BaseModel):
    source: str; join: Join | None = None; measure: Measure
    filters: list[Filter] = []; time: TimeWindow | None = None
    group_by: list[str] = []; time_bucket: tuple[str, Literal["day","week","month","quarter","year"]] | None = None
    order: Literal["asc","desc"] | None = None; top_k: int | None = None
    compare: Compare | None = None
    answer_type: Literal["number","name","list","percent","yes_no","date"]
    unsupported: str | None = None
```

- `OPS: dict[str, list[str]]` — the generic op catalogue, also used in the prompt.
- `CompiledQuery(sql: str, params: list[Any])`
- `PlanNotApplicable(reason: str, hints: list[str])` (Exception)
- `compile_plan(plan: QueryPlan, profile: Profile) -> CompiledQuery`
- `extract_value(result: QueryResult, plan: QueryPlan) -> Any`:
  - number/date → the single cell;
  - name → first column of the first row;
  - list → first-column values;
  - percent → ratio × 100, rounded to 2 decimals;
  - yes_no → `count > 0`.

**Steps:**

- [ ] **Step 1: Write failing tests.** Each test runs the compiled SQL through `Store` on a small frame, and asserts on the value from `extract_value`:
  - `sum` with an `eq` filter;
  - `count_distinct`;
  - `avg` per group + `order desc` + `top_k=1` → name;
  - `time.relative = {unit: month, offset: -1}` against data whose max date is 2026-04-20 → March 2026 only;
  - `compare` pct: April vs March → known value;
  - `ratio` with numerator filters → percent;
  - `yes_no`;
  - join on a detected key;
  - unknown column → `PlanNotApplicable` whose hints include close column names;
  - `plan.unsupported` set → `PlanNotApplicable`;
  - (Review Focus 4) columns named `"order"`, `"Thành tiền"`, `'a"b'`, `"select"` → the query runs.
  - `test_no_domain_ops`: no folded token in `OPS` or in `schema.py` literals is in `{"debt","stock","inventory","salary","payroll","ton kho","cong no","luong"}`. Tokens are split on whitespace only, so that `yes_no` stays one token.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Identifiers are always double-quoted, with `"` escaped.
  - Every literal is a `?` param.
  - Relative periods are resolved against `profile.max_date()`.
  - `compare` is built as two CTEs over the same measure.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: generic query plan schema and SQL compiler`.

### Task 7: Plan normalisation and value resolution

**Files:**
- Create: `src/tallies/plan/normalize.py`
- Test: `tests/plan/test_normalize.py`

**Interfaces — produces:**
- `normalize_plan(raw: dict, profile: Profile) -> QueryPlan`. Raises `PlanNotApplicable` when the plan is still invalid after repairs.
- `Resolution(exact: str | None, candidates: list[str])`
- `resolve_value(col: ColumnProfile, value: str) -> Resolution`. An exact `fold` match gives the canonical value. Otherwise: up to 5 candidates with rapidfuzz `WRatio` ≥ 70 on folded strings.

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - Repairs:
    - agg synonyms `total→sum`, `average|mean→avg`, `number|how many→count`;
    - op `"="→eq`, `"like"→contains`;
    - a scalar in `in` → list;
    - `top_k: "3"` → 3;
    - a column given as folded/lowercase text → the real name;
    - `answer_type: "string"` → `name`.
  - (Review Focus 1) `resolve_value(col with values ["Cà phê sữa","Trà đào"], "ca phe sua").exact == "Cà phê sữa"`.
  - A near-miss (`"cafe sua"`) gives `exact None` and `"Cà phê sữa"` in candidates.
  - Garbage `{"foo": 1}` → `PlanNotApplicable`.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.** Repairs run before pydantic validation. Collect every repair as a string in `plan_repairs` (returned via `PlanNotApplicable.hints` on failure; on success it is attached as a `.repairs` attribute).
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: plan normalisation and value resolution`.

### Task 8: Reliability layer (module B)

**Files:**
- Create in `src/tallies/reliability/`: `__init__.py`, `normalize.py`, `vote.py`, `cascade.py`, `policy.py`, `log.py`, `replay.py`
- Test: `tests/reliability/test_*.py`
- Constraint: this package imports nothing from the rest of `tallies` (a test checks `sys.modules` after a fresh import in a subprocess).

**Interfaces — produces:**
- `normalize_value(v: Any, answer_type: str, ordered: bool = False) -> Hashable`:
  - numbers are rounded to 2 decimals;
  - strings are folded (the module has its own copy of `fold`, to stay independent);
  - lists become a `frozenset` (or a `tuple` when `ordered`);
  - `None` stays `None`.
- `Candidate(value: Any, source: str, weight: float = 1.0, meta: dict = {})`
- `Group(key: Hashable, members: list[Candidate], weight: float)`
- `VoteResult(winner: Candidate | None, share: float, groups: list[Group], split: bool)`
- `vote(cands: list[Candidate], answer_type: str, min_share: float = 0.6) -> VoteResult`. `None` values are ignored; `split = share < min_share`.
- `CascadeResult(value: Any, path: Literal["consensus","fallback"], fast: Any, slow: Any)`
- `cascade(fast: Callable[[], Any], slow: Callable[[], Any], fallback: Callable[[Any, Any], Any], agree: Callable[[Any, Any], bool]) -> CascadeResult`
- `AbstainPolicy(thresholds: dict[str, float] = DEFAULT_THRESHOLDS)` with `.allows(gate: str, p: float) -> bool`. `DEFAULT_THRESHOLDS = {"answerable": 0.5, "judge": 0.5, "vote_share": 0.6}`.
- `RunLog(path: Path)` with `.write(record: dict) -> None` (append JSONL) and `read_log(path) -> list[dict]`.
- Record keys: `id, question, mode, calls[{kind, thinking, elapsed_ms, error, text}], gates[{gate, p, decision}], candidates[{value, source, weight}], final{value, abstained, reason, confidence, path}`.
- `replay(records: list[dict], policy: AbstainPolicy) -> list[dict]`: recomputes `final` from the logged gates and candidates. No model calls.

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - `vote` with values 10.0, 10.004, 12 and weights 1.5/1/1 → winner 10.0, share 2.5/3.5, not split.
  - A 1/1 tie → split.
  - Fold-equal names group together.
  - `cascade` returns `path="consensus"` without calling `fallback` when `agree` is true; otherwise it calls `fallback(fast, slow)`.
  - `replay` with a stricter policy turns a logged answer whose answerable p=0.55 into an abstain at threshold 0.6.
  - Independence test: a subprocess runs `import tallies.reliability; import sys; assert not any(m.startswith("tallies.") and not m.startswith("tallies.reliability") for m in sys.modules if m != "tallies")`.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement the signatures.** Make `tallies/__init__.py` import lazily, so that importing the subpackage does not pull the rest.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: standalone reliability layer (vote, cascade, policy, log, replay)`.

### Task 9: LLM client, output parsing, prompts

**Files:**
- Create: `src/tallies/llm/__init__.py`, `client.py`, `parse.py`, `prompts.py`, `src/tallies/config.py`
- Test: `tests/llm/test_client.py` (uses `httpx.MockTransport`), `tests/llm/test_parse.py`, `tests/llm/test_prompts.py`

**Interfaces — produces:**
- `config.py`: `Settings(base_url: str = "http://localhost:11434/v1", model: str = DEFAULT_MODEL, api_key: str | None = None, thinking_style: Literal["ollama","vllm","none"] = "ollama", decider_url: str | None = None, mode: Literal["fast","full"] = "fast", k_full: int = 3, k_fast: int = 1, plan_think_weight: float = 1.5, thresholds: dict[str, float] = DEFAULT_THRESHOLDS, request_timeout_s: float = 600)`.
  - `Settings.from_env()` reads `TALLIES_*` env vars.
  - `DEFAULT_MODEL = "qwen3.5:9b"`, a provisional value; Task 14 confirms it against what the user can actually pull.
- `LLMResponse(text: str, reasoning: str | None, token_logprobs: list[tuple[str, float]] | None, elapsed_ms: int)`
- `LLMError(Exception)`
- `LLMClient` (Protocol): `chat(messages: list[dict], *, thinking: bool, json_mode: bool = False, logprobs: int = 0, max_tokens: int = 2048) -> LLMResponse`
- `OpenAICompatClient(settings: Settings)`. How thinking is switched:
  - `ollama`: `reasoning_effort: "none"` when off;
  - `vllm`: `chat_template_kwargs: {"enable_thinking": bool}`;
  - `none`: no field.
  - Network or HTTP errors raise `LLMError`.
- `MockLLM(script: list[str | LLMResponse | Exception] | Callable[[list[dict], bool], str | LLMResponse])`. Each item behaves as follows:
  - a `str` becomes `LLMResponse(text=..., reasoning=None, token_logprobs=None, elapsed_ms=0)`;
  - an `Exception` is raised;
  - an `LLMResponse` is returned as-is.
  - `calls` records every request.
- `parse.py`:
  - `extract_json(text: str) -> dict` (strips code fences and prose, takes the first balanced `{…}`; raises `ParseError`);
  - `extract_sql(text: str) -> str` (a ```sql fence, or the first `SELECT`/`WITH` statement).
- `prompts.py`:
  - `plan_messages(question: str, profile_text: str) -> list[dict]` — includes the JSON schema, the `OPS` catalogue and 4 generic few-shot examples (English and Vietnamese, not tied to any industry);
  - `sql_messages(question: str, profile_text: str, hint: str | None) -> list[dict]`;
  - gate prompt builders for `LLMDecider` (Task 10).

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - `MockTransport` asserts the request body has `reasoning_effort == "none"` when `thinking=False` with the `ollama` style, and `chat_template_kwargs.enable_thinking` with the `vllm` style.
  - A connection error raises `LLMError`.
  - `extract_json('Sure! ```json\n{"a": {"b": 1}}\n``` done') == {"a": {"b": 1}}`.
  - Truncated JSON raises `ParseError`.
  - `extract_sql` handles fenced and bare SQL.
  - `plan_messages` contains every op from `OPS` and no Zalo-specific text: assert that `"zalo"` does not appear in the folded prompt.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.** Use `httpx.Client` (not the `openai` package) to keep dependencies small. `reasoning` is read from `message.reasoning_content` or `message.reasoning` when present.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: OpenAI-compatible client, parsing, prompts, settings`.

### Task 10: Deciders

**Files:**
- Create: `src/tallies/decide/__init__.py`, `base.py`, `strands.py`, `llm_fallback.py`, `mock.py`
- Test: `tests/decide/test_strands.py` (`httpx.MockTransport`), `tests/decide/test_llm_fallback.py`

**Interfaces — produces:**
- `Decision(choice: str | None, p: float, probs: dict[str, float], calibrated: bool, raw: dict)`
- `Decider` (Protocol):
  - `yes_no(state: str, question: str) -> Decision` (`p` = P(yes); `choice` is `"yes"` or `"no"`);
  - `choose(state: str, question: str, options: list[str]) -> Decision`;
  - `score(state: str, question: str, scale: list[str]) -> Decision`.
- `StrandsDecider(base_url: str, timeout_s: float = 30)`. Its request/response mapping comes **verbatim from `docs/notes/decider-spike.md`** (Task 0). If the spike was skipped, follow the README shape (spec §5.5: `state` + `questions{type, instructions}`, types `noul|choice|score`), and mark the client "unverified" in its docstring and in the README.
- `LLMDecider(llm: LLMClient)`:
  - Options are lettered A, B, C…; the call is no-think, `max_tokens=1`, `logprobs=5`.
  - Option probabilities = softmax over the letter logprobs → `calibrated=True`.
  - Without logprobs: parse the letter, set `probs = {choice: 1.0}`, `calibrated=False`.
- `MockDecider(answers: dict[str, Decision] | Callable)`.
- `make_decider(settings: Settings, llm: LLMClient) -> Decider`: `StrandsDecider` if `settings.decider_url`, else `LLMDecider`.

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - Strands: a mock server returns a `choice` response with probabilities → `Decision.probs` sums to 1 and `choice` is the argmax.
  - A `noul` response with 0.8 → `p == 0.8`, choice `"yes"`.
  - A server error raises `LLMError`.
  - `LLMDecider` with `MockLLM` logprobs `[("B", -0.1), ("A", -2.5)]` → choice is the B option, `calibrated is True`.
  - Without logprobs, text `"A"` → `calibrated is False`.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.** Fill the `decider` extra in `pyproject.toml` with whatever Task 0 found; leave it empty if the client needs only httpx.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: decider protocol with Strands and LLM-logprob backends`.

### Task 11: The ask pipeline (fast and full)

**Files:**
- Create: `src/tallies/pipeline.py`
- Modify: `src/tallies/__init__.py` (export `ask`, `Agent`, `Answer`)
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `Agent(settings: Settings | None = None, llm: LLMClient | None = None, decider: Decider | None = None, log_path: Path | None = None)`
  - `Agent.load(path: str | Path) -> Session`
  - `Agent.load_frames(tables: dict[str, pd.DataFrame]) -> Session`
  - `Session.tables: dict[str, pd.DataFrame]`, `Session.reports: list[CleaningReport]`, `Session.profile: Profile`
  - `Session.ask(question: str, mode: str | None = None) -> Answer`
  - Module-level `ask(path_or_df, question: str, **settings_overrides) -> Answer`

**Flow** (every step appends a `Step` and log entries):

1. **Gate `answerable`:** `decider.yes_no(render_profile, question)`. If `not policy.allows("answerable", p)`, abstain with `reason="not_answerable"` plus the decider's raw explanation if any.
2. **Gate `route`:** `decider.choose(..., ["plan","sql","clarify"])`.
   - `clarify` → abstain with `reason="needs_clarification"`.
   - `sql` → skip to step 5.
3. **Plan (no-think):** `normalize_plan` → resolve filter values. When there is no exact match, `decider.choose` picks among the candidates + `"none of these"`; `"none of these"` → `PlanNotApplicable`. Then `compile_plan` → `Store.run` → `extract_value`.
4. **Plan (think)**, `mode="full"` only. If both plan values are non-`None` and `normalize_value`-equal → answer with `path="consensus"`, `confidence = p_answerable`.
5. **SQL samples:** `k_fast` or `k_full` samples via `sql_messages`, passing the plan failure reason as `hint`. Each sample is run, and failures are recorded.
6. **Vote:**
   - Candidates are the plan values (the think plan weighted `plan_think_weight`) plus the SQL values.
   - If the vote is split, `decider.choose` judges among the top-3 groups. Each option's text = value + its SQL + up to 5 result rows. The judge's pick wins if `policy.allows("judge", p)`; otherwise abstain with `reason="low_confidence"`.
   - No candidate → abstain with `reason="no_valid_query"`. All LLM calls failed → `reason="llm_error"`.
7. **Final:** `confidence = p_answerable × winner share` (or × judge p). Evidence = the SQL and rows of the winning candidate.

**Steps:**

- [ ] **Step 1: Write failing tests** (all with `MockLLM` + `MockDecider` on a small frame):
  - fast: valid plan → right value, evidence SQL present, `steps` names `["answerable","route","plan","final"]`;
  - fast: plan names an unknown column → SQL fallback is used, value right;
  - full: both plans agree → `path` consensus, no SQL calls made (gates go to `MockDecider`, so `len(MockLLM.calls) == 2`);
  - full: plans disagree, SQL samples split → judge decides;
  - answerable p=0.2 → abstained `not_answerable`;
  - (Review Focus 3) `MockLLM` raising `LLMError` on every call → `abstained`, `reason == "llm_error"`, no exception;
  - LLM returns prose with no JSON or SQL → `reason == "no_valid_query"`;
  - the log file gets one JSONL record whose keys match Task 8's record schema, and `replay(read_log(...), AbstainPolicy())` reproduces the same `final.abstained`.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement** `pipeline.py` per the flow, using `reliability.cascade` / `vote` / `AbstainPolicy` / `RunLog`.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: ask pipeline with fast/full modes and decision gates`.

### Task 12: CLI (`ask`, `inspect`)

**Files:**
- Create: `src/tallies/cli.py`
- Test: `tests/test_cli.py` (typer `CliRunner`; the LLM is injected via a module-level `_agent_factory` that tests monkeypatch)

**Interfaces — produces:**
- `tallies ask FILE QUESTION [--mode fast|full] [--json] [--model M] [--base-url U] [--decider-url U] [--log PATH]`
- `tallies inspect FILE [--json]`: prints the cleaning report + profile; needs no LLM.

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - `inspect` on an xlsx with a subtotal row prints `drop_subtotal`, exit code 0.
  - `ask --json` prints a JSON matching `Answer.to_dict()`.
  - (Review Focus 2) `inspect` on a title-only sheet → exit code 2, message contains the sheet name and no `Traceback`.
  - LLM unreachable → the abstain is printed, exit code 0.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.** Human output shows: the answer (or "Abstained: <reason>"), confidence, SQL, a small rows table, and "uncalibrated" when `Decision.calibrated` is false for any gate.
- [ ] **Step 4: Run the tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: CLI ask and inspect`.

### Task 13: Example datasets and `tallies eval`

**Files:**
- Create:
  - `examples/build_examples.py`
  - generated `examples/{shop_vi,cafe_en,rental_vi,payroll_en}/{data.xlsx|data.csv, questions.jsonl}`
  - `src/tallies/eval.py`
- Modify: `src/tallies/cli.py` (add `eval`)
- Test: `tests/test_examples.py`, `tests/test_eval.py`

**Interfaces — produces:**
- Each `questions.jsonl` line: `{"id": str, "question": str, "answer_type": str, "answer": Any, "answerable": bool}`
- `EvalReport(n: int, right: int, wrong: int, abstained: int, score: float, per_question: list[dict])`
- `run_eval(dir: Path, agent: Agent, mode: str = "fast", log_path: Path | None = None) -> EvalReport`
- CLI: `tallies eval DIR [--mode] [--log]` prints the report table.

**Steps:**

- [ ] **Step 1: Write `build_examples.py`.**
  - Deterministic with `random.Random(7)`.
  - Builds the clean frames, computes each gold answer **from the clean frame with pandas**, then writes the dirty file by injecting traps:
    - shop_vi: subtotal rows, `2tr150` money, Excel-serial dates, continuation rows, spelling variants, a duplicate line;
    - cafe_en: header on row 3, a two-row header, `Total` rows;
    - rental_vi: dd/mm strings;
    - payroll_en: a second sheet and a join key.
  - 12–15 questions per dataset, both languages where natural. Exactly 2 unanswerable per dataset: one missing concept, one out-of-range period.
  - Use only generic question shapes, no domain ops.
- [ ] **Step 2: Write failing tests.**
  - `test_examples.py`: regenerate into `tmp_path` and assert byte-identical `questions.jsonl` to the committed ones.
  - For each dataset, `clean_table` recovers a frame whose recomputed gold answers equal the stored ones. This checks the loader against the traps.
  - `test_eval.py` with a scripted `MockLLM`: right/wrong/abstain counts and `score == (right - wrong) / n`.
  - Unanswerable + abstain counts as right; unanswerable + answered counts as wrong.
- [ ] **Step 3: Run the tests.** Expected: FAIL.
- [ ] **Step 4: Implement** `eval.py` and the CLI command. Answers are compared with `reliability.normalize_value`.
- [ ] **Step 5: Run the full test suite.** Expected: PASS.
- [ ] **Step 6: Commit** `feat: example datasets and eval command`.

### Task 14: One small real-model smoke run (needs the user)

**Files:**
- Create: `docs/notes/smoke-run.md`
- Possibly modify: `src/tallies/llm/prompts.py`, `plan/normalize.py`, `config.py` (`DEFAULT_MODEL`)

**Steps:**

- [ ] **Step 1: Ask the user for an endpoint.** Ollama is **not installed** on the laptop (checked 2026-11-28). Options to offer: install Ollama and pull a small model (state its size), or point to an OpenAI-compatible endpoint the user already runs. No paid API.
- [ ] **Step 2: Run the smoke.**
  - `tallies eval examples/shop_vi --mode fast --log runs/smoke_fast.jsonl` limited to 5 questions (add `--limit N` to `eval` in this task, with a test).
  - Then the same with `--mode full` on 3 questions.
- [ ] **Step 3: Tabulate every error class in `docs/notes/smoke-run.md`:** parse errors, `PlanNotApplicable` reasons, SQL errors, timeouts, abstain reasons. Fix the prompt/normalize bugs found, each with a regression test built from the logged raw output.
- [ ] **Step 4: Set `DEFAULT_MODEL` to the model used.** Record its latency per question on CPU. This is a note, not a README claim.
- [ ] **Step 5: Run the full suite (PASS), then commit** `fix: prompt and parsing fixes from real-model smoke run`.

### Task 15: README, module-B example, web UI, packaging check

**Files:**
- Create:
  - `src/tallies/ui/app.py`
  - `examples/reliability_demo.py`
  - `docs/architecture.md` (the flow diagram from spec §5)
- Modify: `README.md`, `src/tallies/cli.py` (add `ui`)
- Test: `tests/test_ui.py` (builds the gradio Blocks without launching; skipped *only* by `pytest.importorskip("gradio")` when the extra is absent — the CI job installs `.[ui]` so it runs there), `tests/test_reliability_demo.py`

**Steps:**

- [ ] **Step 1: Write failing tests.**
  - The UI builder returns a `gr.Blocks` with a file input, a question box, and answer/evidence/report outputs.
  - `reliability_demo.main()` runs without tallies's spreadsheet modules and prints a vote result.
- [ ] **Step 2: Run the tests.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - **UI:** `tallies ui` starts gradio on localhost. Upload → `inspect` view; question → `Answer` with SQL and rows.
  - **README (English) sections:**
    - what it is;
    - 5-minute quickstart (Ollama);
    - how it works (link `docs/architecture.md`);
    - "Why it abstains", stating that the gate thresholds are uncalibrated defaults set in `Settings.thresholds`;
    - optional Decider setup, marked unverified if Task 0 was skipped;
    - using `tallies.reliability` alone;
    - "No benchmark numbers — run `tallies eval examples/`";
    - license.
  - **GIF:** record it after Task 14 if a model endpoint exists. Otherwise leave it out of the README; never use a placeholder image.
- [ ] **Step 4: Packaging check.**
  - `uv build`, then install the wheel into a fresh venv in the scratchpad.
  - Run `tallies inspect examples/shop_vi/data.xlsx` (expect exit 0 and `drop_subtotal` in the output) and `python -c "import tallies.reliability"`.
- [ ] **Step 5: Run the full suite (PASS).** Grep for leftovers: `rg -n "TODO|FIXME|pytest.skip|xfail" src tests` must be empty, except the single `importorskip("gradio")`.
- [ ] **Step 6: Commit** `docs: README, architecture, UI, reliability demo`.
