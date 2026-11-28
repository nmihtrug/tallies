"""Reliability layer: voting, cascades, abstention and log replay.

Self-contained: it imports nothing from the rest of tallies, so it can wrap any LLM task.
"""

from tallies.reliability.cascade import CascadeResult, cascade
from tallies.reliability.log import RunLog, read_log
from tallies.reliability.normalize import normalize_value
from tallies.reliability.policy import DEFAULT_THRESHOLDS, AbstainPolicy
from tallies.reliability.replay import finalize, replay
from tallies.reliability.vote import Candidate, Group, VoteResult, vote

__all__ = [
    "AbstainPolicy", "Candidate", "CascadeResult", "DEFAULT_THRESHOLDS", "Group", "RunLog", "VoteResult",
    "cascade", "finalize", "normalize_value", "read_log", "replay", "vote",
]
