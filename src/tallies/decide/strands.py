"""Client for a Strands Decider server (POST /v1/systemone). API verified in docs/notes/decider-spike.md."""

from __future__ import annotations

from contextlib import contextmanager

import httpx

from tallies.decide.base import Decision
from tallies.llm.client import LLMError

MAX_STATE_CHARS = 5000  # v1 models have a 4096-token window


@contextmanager
def _malformed(answer: dict):
    try:
        yield
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as e:
        raise LLMError(f"decider: malformed answer {str(answer)[:200]}") from e


class StrandsDecider:
    def __init__(self, base_url: str, timeout_s: float = 60.0, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout_s, transport=transport)

    def _ask(self, state: str, question: dict) -> dict:
        if len(state) > MAX_STATE_CHARS:
            state = state[: MAX_STATE_CHARS - 20] + "\n... (truncated)"
        try:
            r = self._http.post("/v1/systemone", json={"state": state, "questions": {"q": question}})
        except httpx.HTTPError as e:
            raise LLMError(f"decider: {type(e).__name__}: {e}") from e
        if r.status_code >= 400:
            raise LLMError(f"decider HTTP {r.status_code}: {r.text[:300]}")
        try:
            return r.json()["answers"]["q"]
        except (ValueError, KeyError) as e:
            raise LLMError(f"decider: unexpected response {r.text[:300]}") from e

    def yes_no(self, state: str, question: str, criteria: dict[str, str] | None = None) -> Decision:
        q = {"type": "noul", "instructions": question}
        if criteria:
            q["criteria"] = criteria
        a = self._ask(state, q)
        with _malformed(a):
            p = float(a["noul"])
        return Decision("yes" if p >= 0.5 else "no", p, {"yes": p, "no": 1 - p}, True, a)

    def choose(self, state: str, question: str, options: list[str]) -> Decision:
        a = self._ask(state, {"type": "choice", "instructions": question, "criteria": {o: None for o in options}})
        with _malformed(a):
            probs = {k: float(v) for k, v in a["probabilities"].items() if k in options}
            choice = max(probs, key=probs.get)
        return Decision(choice, probs[choice], probs, True, a)

    def score(self, state: str, question: str, scale: list[str]) -> Decision:
        a = self._ask(state, {"type": "score", "instructions": question, "criteria": list(scale)})
        with _malformed(a):
            by_level = {scale[int(k)]: float(v) for k, v in a["probabilities"].items()}
            choice = max(by_level, key=by_level.get)
        return Decision(choice, by_level[choice], by_level, True, a)
