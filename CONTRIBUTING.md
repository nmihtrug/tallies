# Contributing

Issues and pull requests are welcome.

## Setup

```bash
git clone https://github.com/nmihtrug/tallies.git
cd tallies
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,ui]"
pytest
```

The test suite uses scripted mock models, so it needs no GPU, network or API key.

## Guidelines

- Add a failing test first for every bug fix; `tests/test_regressions.py` collects end-to-end cases.
- Keep plan operations generic. Do not add operations that only make sense for one kind of business.
- New loader rules must record what they change in the cleaning report.
- Generated SQL must stay read-only; do not execute model output in any other way.
- If you change example data, regenerate it with `python examples/build_examples.py`; `tests/test_examples.py`
  checks that the files and gold answers match.
