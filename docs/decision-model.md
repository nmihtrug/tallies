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
