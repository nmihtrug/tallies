"""The decider interface: typed yes/no, choice and score decisions with probabilities."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Decision:
    choice: str | None
    p: float  # probability of `choice` (for yes_no: probability of "yes")
    probs: dict[str, float]
    calibrated: bool
    raw: dict = field(default_factory=dict)


class Decider(Protocol):
    def yes_no(self, state: str, question: str, criteria: dict[str, str] | None = None) -> Decision: ...

    def choose(self, state: str, question: str, options: list[str]) -> Decision: ...

    def score(self, state: str, question: str, scale: list[str]) -> Decision: ...
