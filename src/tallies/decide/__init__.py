"""Decision gates: Strands Decider over HTTP, or the chat model itself."""

from __future__ import annotations

from tallies.config import Settings
from tallies.decide.base import Decider, Decision
from tallies.decide.llm_fallback import LLMDecider
from tallies.decide.mock import MockDecider
from tallies.decide.strands import StrandsDecider
from tallies.llm.client import LLMClient, LLMError


class FallbackDecider:
    """Ask `primary`; when it fails (server down, prompt too long) ask `secondary` instead."""

    def __init__(self, primary: Decider, secondary: Decider):
        self.primary, self.secondary = primary, secondary

    def _try(self, method: str, *args, **kw) -> Decision:
        try:
            return getattr(self.primary, method)(*args, **kw)
        except LLMError as e:
            d = getattr(self.secondary, method)(*args, **kw)
            d.raw = {**d.raw, "fallback": True, "primary_error": str(e)[:200]}
            return d

    def yes_no(self, state, question, criteria=None) -> Decision:
        return self._try("yes_no", state, question, criteria)

    def choose(self, state, question, options) -> Decision:
        return self._try("choose", state, question, options)

    def score(self, state, question, scale) -> Decision:
        return self._try("score", state, question, scale)


def make_decider(settings: Settings, llm: LLMClient) -> Decider:
    if settings.decider_url:
        chat = LLMDecider(llm)
        dec = FallbackDecider(StrandsDecider(settings.decider_url), chat)
        # Strands Decider rated most clear example questions as needing clarification, so the
        # answer-or-clarify gate stays with the chat model (docs/decision-model.md).
        dec.route_decider = chat
        return dec
    return LLMDecider(llm)


__all__ = ["Decider", "Decision", "FallbackDecider", "LLMDecider", "MockDecider", "StrandsDecider", "make_decider"]
