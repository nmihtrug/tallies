import json

import httpx
import pytest

from tallies.config import Settings
from tallies.decide import FallbackDecider, LLMDecider, MockDecider, StrandsDecider, make_decider
from tallies.decide.base import Decision
from tallies.llm.client import LLMError, MockLLM


def _strands(handler):
    return StrandsDecider("http://decider.test", transport=httpx.MockTransport(handler))


def test_choice_maps_probabilities():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"answers": {"q": {"type": "choice", "choice": "b",
                                                            "probabilities": {"a": 0.1, "b": 0.7, "c": 0.2},
                                                            "confidence": 0.6}}, "latency_ms": 5})
    d = _strands(h).choose("state", "Which?", ["a", "b", "c"])
    assert d.choice == "b" and d.p == 0.7 and d.calibrated and sum(d.probs.values()) == pytest.approx(1.0)
    assert seen["questions"]["q"] == {"type": "choice", "instructions": "Which?",
                                      "criteria": {"a": None, "b": None, "c": None}}


def test_noul_with_criteria():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"answers": {"q": {"type": "noul", "noul": 0.8}}})
    d = _strands(h).yes_no("s", "Answerable?", criteria={"true": "yes it is", "false": "no"})
    assert d.p == 0.8 and d.choice == "yes"
    assert seen["questions"]["q"]["criteria"] == {"true": "yes it is", "false": "no"}


def test_score_picks_most_likely_level():
    def h(req):
        return httpx.Response(200, json={"answers": {"q": {"type": "score", "score": 1.2,
                                                            "probabilities": {"0": 0.2, "1": 0.5, "2": 0.3}}}})
    d = _strands(h).score("s", "How?", ["low", "mid", "high"])
    assert d.choice == "mid" and d.p == 0.5


def test_state_is_capped():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"answers": {"q": {"type": "noul", "noul": 0.5}}})
    _strands(h).yes_no("x" * 20000, "q")
    assert len(seen["state"]) <= 5000


def test_server_error_raises_llmerror():
    with pytest.raises(LLMError, match="422"):
        _strands(lambda req: httpx.Response(422, json={"detail": "too long"})).yes_no("s", "q")


def test_fallback_decider_uses_secondary_on_error():
    def boom(req):
        raise httpx.ConnectError("down")
    secondary = MockDecider(lambda kind, state, q, opts: Decision("yes", 0.9, {"yes": 0.9, "no": 0.1}, True, {}))
    d = FallbackDecider(_strands(boom), secondary).yes_no("s", "q")
    assert d.p == 0.9 and d.raw.get("fallback") is True


def test_make_decider_picks_backend():
    llm = MockLLM([])
    assert isinstance(make_decider(Settings(), llm), LLMDecider)
    assert isinstance(make_decider(Settings(decider_url="http://x"), llm), FallbackDecider)


def test_strands_decider_leaves_the_route_to_the_chat_model():
    dec = make_decider(Settings(decider_url="http://decider.test"), MockLLM([]))
    assert isinstance(dec.route_decider, LLMDecider)
    assert not hasattr(make_decider(Settings(), MockLLM([])), "route_decider")
