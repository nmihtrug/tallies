"""Thresholds that decide when to abstain. Defaults are uncalibrated; see docs/notes/decider-spike.md."""

from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_THRESHOLDS: dict[str, float] = {"answerable": 0.25, "judge": 0.5, "vote_share": 0.6}


@dataclass
class AbstainPolicy:
    thresholds: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_THRESHOLDS))

    def __post_init__(self) -> None:
        self.thresholds = {**DEFAULT_THRESHOLDS, **self.thresholds}

    def threshold(self, gate: str) -> float:
        return self.thresholds.get(gate, 0.5)

    def allows(self, gate: str, p: float) -> bool:
        return p >= self.threshold(gate)
