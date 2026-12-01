"""Run a folder of questions with gold answers and count right / wrong / abstained.

A dataset folder holds one data file (data.xlsx, data.csv or data.parquet) and questions.jsonl with
{"id", "question", "answer_type", "answer", "answerable"} per line. A parent folder of such folders runs all.
Score = (right - wrong) / n. Abstaining on an unanswerable question is right; answering it is wrong.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tallies.pipeline import Agent
from tallies.reliability import RunLog, normalize_value

DATA_NAMES = ("data.xlsx", "data.csv", "data.parquet")


@dataclass
class EvalReport:
    n: int = 0
    right: int = 0
    wrong: int = 0
    abstained: int = 0
    score: float = 0.0
    per_question: list[dict] = field(default_factory=list)


def dataset_dirs(root: Path) -> list[Path]:
    root = Path(root)
    if (root / "questions.jsonl").exists():
        return [root]
    return sorted(p for p in root.iterdir() if (p / "questions.jsonl").exists())


def outcome(gold: dict, abstained: bool, value: Any) -> str:
    if not gold["answerable"]:
        return "right" if abstained else "wrong"
    if abstained:
        return "abstain"
    t = gold["answer_type"]
    if isinstance(value, (list, tuple)) and len(value) == 1 and not isinstance(gold["answer"], (list, tuple)):
        value = value[0]  # a one-item list answers a single-value question
    return "right" if normalize_value(value, t) == normalize_value(gold["answer"], t) else "wrong"


def run_eval(dir: Path, agent: Agent, mode: str = "fast", log_path: Path | None = None,
             limit: int | None = None) -> EvalReport:
    if log_path is not None:
        agent.log = RunLog(log_path)
    rep = EvalReport()
    for d in dataset_dirs(Path(dir)):
        data = next((d / n for n in DATA_NAMES if (d / n).exists()), None)
        if data is None:
            raise FileNotFoundError(f"{d} has questions.jsonl but no data file ({', '.join(DATA_NAMES)})")
        session = agent.load(data)
        golds = [json.loads(x) for x in (d / "questions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        for gold in golds:
            if limit is not None and rep.n >= limit:
                break
            a = session.ask(gold["question"], mode=mode, qid=gold["id"])
            o = outcome(gold, a.abstained, a.value)
            rep.n += 1
            rep.right += o == "right"
            rep.wrong += o == "wrong"
            rep.abstained += o == "abstain"
            rep.per_question.append({"id": gold["id"], "dataset": d.name, "outcome": o, "value": a.value,
                                     "gold": gold["answer"], "reason": a.reason})
    rep.score = round((rep.right - rep.wrong) / rep.n, 4) if rep.n else 0.0
    return rep
