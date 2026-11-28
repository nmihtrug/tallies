import importlib.util
import json
from pathlib import Path

import pytest

from tallies.load.clean import clean_table
from tallies.load.read import read_file
from tallies.reliability import normalize_value

EX = Path(__file__).resolve().parent.parent / "examples"
spec = importlib.util.spec_from_file_location("build_examples", EX / "build_examples.py")
build_examples = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_examples)


def _questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_regeneration_is_deterministic(tmp_path):
    build_examples.build(tmp_path)
    for name in build_examples.DATASETS:
        assert (tmp_path / name / "questions.jsonl").read_bytes() == (EX / name / "questions.jsonl").read_bytes()


@pytest.mark.parametrize("name", list(build_examples.DATASETS))
def test_loader_recovers_gold_answers_from_dirty_files(name):
    data = next(p for p in (EX / name).iterdir() if p.name.startswith("data."))
    frames = {raw.name: clean_table(raw)[0] for raw in read_file(data)}
    _, questions, _ = build_examples.DATASETS[name]
    recomputed = {q["id"]: q for q in questions(frames)}
    for gold in _questions(EX / name / "questions.jsonl"):
        got = recomputed[gold["id"]]["answer"]
        t = gold["answer_type"]
        assert normalize_value(got, t) == normalize_value(gold["answer"], t), gold["id"]


@pytest.mark.parametrize("name", list(build_examples.DATASETS))
def test_each_dataset_has_two_unanswerable(name):
    qs = _questions(EX / name / "questions.jsonl")
    assert 10 <= len(qs) <= 15
    assert sum(not q["answerable"] for q in qs) == 2
