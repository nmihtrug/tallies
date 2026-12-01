# Using a decision model for the gates

A *decision model* does not write text. Given a context and a list of options, it returns one probability per
option. [Strands Decider](https://github.com/strands-labs/strands-decider) (AWS, Apache-2.0) is one; tallies
can use it for its decision gates through `--decider-url`. Without it, the chat model answers the gate
questions itself.

## Setup

```bash
pip install git+https://github.com/strands-labs/strands-decider    # Python 3.11+, installs torch
strands-decider serve StrandsAgents/strands-decider-2B-qwen3.5-v1-2610 --port 8000
tallies ask data.xlsx "..." --decider-url http://localhost:8000
```

On a CPU the library loads the v1 2B model in float32, about 7 GiB of RAM, and warms up before serving. On a
machine with about 8 GB free that process was killed for lack of memory. Keeping the weights in bfloat16
(the library's `SystemOneEngine._upcast_torso_for_cpu` turned into a no-op) and starting with
`--no-warmup` made it fit, at some cost in speed.

## API

`POST /v1/systemone` with `{"state": <text>, "questions": {<name>: <question>}}`.

| Type | Question fields | Answer fields |
|---|---|---|
| `noul` (yes/no) | `instructions`, optional `criteria: {"true": ..., "false": ...}` | `noul`: P(true) |
| `choice` | `instructions`, `criteria: {option: description or null}` (2 to 255 options) | `choice`, `probabilities`, `confidence` |
| `score` | `instructions`, `criteria: [levels, lowest first]` (2 to 10) | `score`, `probabilities`, `confidence` |

v1 models have a 4096-token window, so tallies caps the state it sends at 5000 characters. A longer prompt
returns HTTP 422; tallies then asks the chat model for that decision and records the switch in the log.

## What it did on a few hand examples

CPU only, bfloat16, about 150 input tokens per call:

| Question | Result |
|---|---|
| Which column is "doanh thu" (revenue)? | the right column at 0.97 |
| Which stored value is "cafe sua"? | `Cà phê sữa` at 0.97, "none of these" at 0.01 |
| Judge two candidate answers | the right one at 0.79 |
| Answerable? (question the table can answer) | 0.38 to 0.59 |
| Answerable? (missing concept or period) | 0.06 to 0.22 |

Choosing among concrete options worked well. The answerable gate separated the two kinds of question but
scored answerable ones low, which is why the default `answerable` threshold is 0.25 rather than 0.5. Each
call took 4 to 5 seconds on that machine. These are a handful of examples, not a calibration.

## On the 48 example questions

Each gate was asked of Strands Decider for all 48 questions in [examples/](../examples), with no chat model
involved:

| Gate, phrasing | Answerable questions passing at 0.25 | Unanswerable questions passing |
|---|---|---|
| answerable: `Question: ...` with yes/no criteria (old) | 28 / 40 | 0 / 8 |
| answerable: "Can this question be answered using only these tables?" with criteria | 35 / 40 | 0 / 8 |
| answerable: the same question, no criteria (current) | 39 / 40 | 0 / 8 |

- **Answerable gate.** With the plain question and no criteria, every answerable question scored at least
  0.22 and every unanswerable one at most 0.17. tallies now asks that question for both backends.
- **Answer-or-clarify gate.** None of the 48 questions is vague, yet the decider put "clarify" above 0.5 on
  37 of the 40 answerable ones. Rewording it as a yes/no question still flagged 11. So when `--decider-url`
  is set, this gate stays with the chat model.
- **Caveat.** These phrasings were chosen on the same 48 questions, so the results above are optimistic.

End to end, in fast mode, with the decider on a shared 16-core CPU:

| Model | Without decider | With decider | Seconds per question (without / with) |
|---|---|---|---|
| Qwen3.5-9B (vLLM, returns logprobs) | 44 / 48 | 43 / 48 | 9 / 30 |
| Claude Haiku 4.5 (no logprobs) | 44 / 48 | 44 / 48 | 6 / 32 |

- **Accuracy did not change.** Both models already declined all 8 unanswerable questions without the
  decider.
- **One answerable question was blocked.** The decider scored `shop_vi-09` at 0.22, below the threshold, for
  both models.
- **Haiku's 3 or 4 declines came from its own answer-or-clarify gate.** That gate is a hard yes or no without
  logprobs, and it varies between runs: an earlier run declined none of these questions.
- **What the decider adds is calibrated probabilities from a model too small to need a GPU.** On this set
  that bought no extra accuracy and cost about 25 seconds per question on a CPU.
