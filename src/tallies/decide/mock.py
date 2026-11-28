"""A scripted decider for tests and demos."""

from __future__ import annotations

from typing import Callable

from tallies.decide.base import Decision

Rule = Callable[[str, str, str, list[str] | None], Decision]


class MockDecider:
    """`rule(kind, state, question, options)` returns the Decision; every call is recorded."""

    def __init__(self, rule: Rule):
        self.rule = rule
        self.calls: list[tuple[str, str, list[str] | None]] = []

    def _go(self, kind: str, state: str, question: str, options: list[str] | None) -> Decision:
        self.calls.append((kind, question, options))
        return self.rule(kind, state, question, options)

    def yes_no(self, state: str, question: str, criteria: dict[str, str] | None = None) -> Decision:
        return self._go("yes_no", state, question, None)

    def choose(self, state: str, question: str, options: list[str]) -> Decision:
        return self._go("choose", state, question, options)

    def score(self, state: str, question: str, scale: list[str]) -> Decision:
        return self._go("score", state, question, scale)
