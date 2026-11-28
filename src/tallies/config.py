"""Runtime settings, from arguments or TALLIES_* environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from typing import Literal

from tallies.reliability.policy import DEFAULT_THRESHOLDS

DEFAULT_MODEL = "qwen3.5:4b"  # the model used in the smoke run (docs/notes/smoke-run.md)


@dataclass
class Settings:
    base_url: str = "http://localhost:11434/v1"
    model: str = DEFAULT_MODEL
    api_key: str | None = None
    thinking_style: Literal["ollama", "vllm", "none"] = "ollama"
    decider_url: str | None = None
    mode: Literal["fast", "full"] = "fast"
    k_full: int = 3
    k_fast: int = 1
    plan_think_weight: float = 1.5
    thresholds: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_THRESHOLDS))
    request_timeout_s: float = 600.0
    sql_timeout_s: float = 10.0

    def with_endpoint(self, base_url: str | None = None, model: str | None = None, api_key: str | None = None,
                      thinking_style: str | None = None) -> "Settings":
        """A copy pointing at another OpenAI-compatible endpoint; blank fields keep the current values."""
        changes = {k: v.strip() for k, v in {"base_url": base_url, "model": model, "api_key": api_key,
                                             "thinking_style": thinking_style}.items() if v and v.strip()}
        return replace(self, **changes) if changes else self

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        env = {
            "base_url": os.environ.get("TALLIES_BASE_URL"),
            "model": os.environ.get("TALLIES_MODEL"),
            "api_key": os.environ.get("TALLIES_API_KEY"),
            "thinking_style": os.environ.get("TALLIES_THINKING_STYLE"),
            "decider_url": os.environ.get("TALLIES_DECIDER_URL"),
            "mode": os.environ.get("TALLIES_MODE"),
        }
        kw = {k: v for k, v in env.items() if v}
        kw.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**kw)
