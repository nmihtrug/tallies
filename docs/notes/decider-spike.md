# Strands Decider spike (Task 0, 2026-11-28)

Throwaway check that the decision model installs, answers the three question types, and what it costs.
Raw responses: `decider-spike.jsonl`; client script: `decider-spike.py`.

## Setup

- Host: a shared 16-core x86 server, **CPU only** (GPUs not used), 15 GB RAM with ~8 GB free.
- Package: `pip install -e` of `github.com/strands-labs/strands-decider` (commit at clone time, 2026-11-28),
  with CPU wheels of torch 2.15 / torchvision. Python >= 3.11 required by the package.
- Model: `StrandsAgents/strands-decider-2B-qwen3.5-v1-2610` (adapter + readout; the Qwen3.5-2B base is pulled on first start).
- The library upcasts the v1 torso to fp32 on CPU (~7 GiB) and runs a warmup; that was **OOM-killed** with 8 GB free.
  The spike kept the torso in bf16 by patching `SystemOneEngine._upcast_torso_for_cpu` to a no-op
  (`serve_bf16.py` in the spike script) and started with `--no-warmup --max-batch 4`.

## API (verified)

`POST /v1/systemone` with `{"state": <text>, "questions": {<name>: <question>}}`.

| type | question fields | answer fields |
|---|---|---|
| `noul` | `instructions`, optional `criteria: {"true": str, "false": str}` | `noul`: P(true), 4 decimals |
| `choice` | `instructions`, `criteria: {option: description or null}` (2..255 options) | `choice`, `probabilities{option: p}`, `confidence` |
| `score` | `instructions`, `criteria: [level descriptions, lowest first]` (2..10) | `score` (expected level), `probabilities{"0".."L-1"}`, `legend`, `confidence` |

Responses also carry `usage.input_tokens` and `latency_ms`. A too-long prompt returns **HTTP 422** with
`detail: "prompt of N tokens ... exceeds the context window of 4096 tokens"` (v1 limit: 4096 tokens).

## Results (12 calls)

| case | result |
|---|---|
| answerable? EN, answerable | noul 0.38 (0.55 with true/false criteria) |
| answerable? EN, missing concept (gender) | 0.07 (0.22 with criteria) |
| answerable? VI, answerable | 0.59 |
| answerable? VI, missing concept | 0.16 |
| answerable? VI, period outside data | 0.06 |
| which column is "doanh thu" (VI) | `thanh_tien` 0.97 |
| which stored value is "cafe sua" (VI) | `Cà phê sữa` 0.97, "none of these" 0.01 |
| judge two candidate answers (EN) | right one 0.79 |
| score: ambiguity of "best product?" | spread over levels, confidence 0.36 |
| state of ~9.4k tokens | 422, context window 4096 |

Latency: 4.2-5.3 s per call on this CPU (bf16), ~150 input tokens.

## Decisions taken from this

- `choose` (column/value mapping, judge) looks reliable; `yes_no` for answerability separates the cases but
  sits low (answerable questions at 0.38-0.59), so the default `answerable` threshold is **0.25**, not 0.5,
  and the question is sent with true/false criteria. Still uncalibrated: 7 hand examples only.
- Decider state is capped at **5000 characters** (v1 window 4096 tokens; this text ran ~1.8 chars/token).
  A 422 is treated as a decider error, and the pipeline then falls back to the LLM decider for that gate.
- Each gate costs ~5 s on CPU; `fast` mode therefore makes at most the answerable + route calls plus
  value resolution only when needed.
- The `decider` extra stays empty: the client only needs httpx; the server is installed separately.
