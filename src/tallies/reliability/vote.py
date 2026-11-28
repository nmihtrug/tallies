"""Weighted voting over candidate answers grouped by their normalised value."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Hashable

from tallies.reliability.normalize import normalize_value


@dataclass
class Candidate:
    value: Any
    source: str
    weight: float = 1.0
    meta: dict = field(default_factory=dict)


@dataclass
class Group:
    key: Hashable
    members: list[Candidate]
    weight: float


@dataclass
class VoteResult:
    winner: Candidate | None
    share: float
    groups: list[Group]
    split: bool


def vote(cands: list[Candidate], answer_type: str, min_share: float = 0.6, ordered: bool = False) -> VoteResult:
    groups: dict[Hashable, Group] = {}
    for c in cands:
        key = normalize_value(c.value, answer_type, ordered)
        if key is None:
            continue
        g = groups.setdefault(key, Group(key, [], 0.0))
        g.members.append(c)
        g.weight += c.weight
    ranked = sorted(groups.values(), key=lambda g: -g.weight)
    total = sum(g.weight for g in ranked)
    if not ranked or total <= 0:
        return VoteResult(None, 0.0, [], False)
    top = ranked[0]
    tie = len(ranked) > 1 and ranked[1].weight == top.weight
    share = top.weight / total
    winner = max(top.members, key=lambda c: c.weight)
    return VoteResult(winner, share, ranked, tie or share < min_share)
