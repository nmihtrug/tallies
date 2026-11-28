"""A decider built on the chat model itself: one-token answers, probabilities from logprobs when available."""

from __future__ import annotations

import math
import re

from tallies.decide.base import Decision
from tallies.llm.client import LLMClient, LLMError
from tallies.llm.prompts import choice_messages
from tallies.text import fold

REASONING_RETRY_TOKENS = 512
_LETTER = re.compile(r"[\W_]*([A-Z])(?![A-Za-z])")


class LLMDecider:
    def __init__(self, llm: LLMClient):
        self.llm = llm

    def choose(self, state: str, question: str, options: list[str]) -> Decision:
        msgs, letters = choice_messages(state, question, options)
        r = self.llm.chat(msgs, thinking=False, max_tokens=1, logprobs=5)
        if not r.text.strip() and not r.token_logprobs:
            # Reasoning models spend the first tokens thinking even with thinking off: give room to answer.
            r = self.llm.chat(msgs, thinking=False, max_tokens=REASONING_RETRY_TOKENS)
        by_letter = dict(zip(letters, options))
        if r.token_logprobs:
            best: dict[str, float] = {}
            for tok, lp in r.token_logprobs:
                t = tok.strip().upper()
                if t in by_letter:
                    best[t] = max(best.get(t, -math.inf), lp)
            if best:
                z = sum(math.exp(v) for v in best.values())
                probs = {by_letter[l]: (math.exp(best[l]) / z if l in best else 0.0) for l in letters}
                choice = max(probs, key=probs.get)
                return Decision(choice, probs[choice], probs, True, {"text": r.text})
        said = fold(r.text)
        words = [o for o in options if said.startswith(fold(o)) and len(fold(o)) > 1]
        m = _LETTER.match(r.text)
        if len(words) == 1:
            choice = words[0]
        elif m and m.group(1) in by_letter:
            choice = by_letter[m.group(1)]
        else:
            raise LLMError(f"decider reply is not one of the options: {r.text[:80]!r}")
        return Decision(choice, 1.0, {choice: 1.0}, False, {"text": r.text})

    def yes_no(self, state: str, question: str, criteria: dict[str, str] | None = None) -> Decision:
        if criteria:
            question += f"\nyes = {criteria.get('true', 'it holds')}; no = {criteria.get('false', 'it does not hold')}"
        d = self.choose(state, question, ["yes", "no"])
        p_yes = d.probs.get("yes", 0.0)
        return Decision(d.choice, p_yes, d.probs, d.calibrated, d.raw)

    def score(self, state: str, question: str, scale: list[str]) -> Decision:
        return self.choose(state, question, scale)
