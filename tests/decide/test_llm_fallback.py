import pytest

from tallies.decide import LLMDecider
from tallies.llm.client import LLMResponse, MockLLM


def test_logprobs_softmax_over_letters():
    llm = MockLLM([LLMResponse("B", None, [("B", -0.1), ("A", -2.5), (" C", -6.0), ("x", -0.5)], 0)])
    d = LLMDecider(llm).choose("s", "Which?", ["alpha", "beta", "gamma"])
    assert d.choice == "beta" and d.calibrated is True
    assert d.probs["beta"] > d.probs["alpha"] > d.probs["gamma"]
    assert sum(d.probs.values()) == pytest.approx(1.0)
    call = llm.calls[0]
    assert call["thinking"] is False and call["max_tokens"] == 1 and call["logprobs"] == 5


def test_without_logprobs_is_uncalibrated():
    d = LLMDecider(MockLLM(["A"])).choose("s", "Which?", ["alpha", "beta"])
    assert d.choice == "alpha" and d.calibrated is False and d.p == 1.0


def test_yes_no_probability_of_yes():
    llm = MockLLM([LLMResponse("A", None, [("A", -0.2), ("B", -1.8)], 0)])
    d = LLMDecider(llm).yes_no("s", "Answerable?")
    assert d.choice == "yes" and 0.5 < d.p < 1.0


def test_unparseable_answer_raises():
    from tallies.llm.client import LLMError

    with pytest.raises(LLMError):
        LLMDecider(MockLLM(["maybe"])).choose("s", "Which?", ["alpha", "beta"])


def test_reasoning_model_with_empty_one_token_reply_is_retried_with_room_to_answer():
    llm = MockLLM([LLMResponse("", "We need to decide...", None, 0), LLMResponse("A", "...", None, 0)])
    d = LLMDecider(llm).yes_no("s", "Answerable?")
    assert d.choice == "yes" and d.calibrated is False
    assert llm.calls[0]["max_tokens"] == 1 and llm.calls[1]["max_tokens"] >= 256
