import json

import httpx
import pytest

from tallies.config import Settings
from tallies.llm.client import LLMError, LLMResponse, MockLLM, OpenAICompatClient


def _client(style, handler):
    s = Settings(base_url="http://llm.test/v1", model="m", thinking_style=style)
    return OpenAICompatClient(s, transport=httpx.MockTransport(handler))


def _ok(content, reasoning=None, logprobs=None):
    msg = {"role": "assistant", "content": content}
    if reasoning:
        msg["reasoning_content"] = reasoning
    choice = {"message": msg}
    if logprobs:
        choice["logprobs"] = {"content": [{"token": logprobs[0][0], "logprob": logprobs[0][1],
                                           "top_logprobs": [{"token": t, "logprob": lp} for t, lp in logprobs]}]}
    return httpx.Response(200, json={"choices": [choice]})


def test_ollama_thinking_off_sends_reasoning_effort_none():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return _ok("hi")
    r = _client("ollama", h).chat([{"role": "user", "content": "x"}], thinking=False)
    assert seen["reasoning_effort"] == "none" and seen["model"] == "m" and r.text == "hi"


def test_vllm_thinking_flag():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return _ok("hi", reasoning="because")
    r = _client("vllm", h).chat([{"role": "user", "content": "x"}], thinking=True, json_mode=True)
    assert seen["chat_template_kwargs"] == {"enable_thinking": True}
    assert seen["response_format"] == {"type": "json_object"}
    assert r.reasoning == "because"


def test_inline_think_block_is_split_out():
    r = _client("none", lambda req: _ok("<think>hmm</think>\n{\"a\": 1}")).chat([], thinking=True)
    assert r.text.strip() == '{"a": 1}' and r.reasoning == "hmm"


def test_logprobs_requested_and_parsed():
    seen = {}

    def h(req):
        seen.update(json.loads(req.content))
        return _ok("B", logprobs=[("B", -0.1), ("A", -2.5)])
    r = _client("ollama", h).chat([], thinking=False, logprobs=5, max_tokens=1)
    assert seen["logprobs"] is True and seen["top_logprobs"] == 5 and seen["max_tokens"] == 1
    assert r.token_logprobs == [("B", -0.1), ("A", -2.5)]


def test_http_error_and_connection_error_raise_llmerror():
    with pytest.raises(LLMError, match="500"):
        _client("none", lambda req: httpx.Response(500, text="boom")).chat([], thinking=False)

    def down(req):
        raise httpx.ConnectError("refused")
    with pytest.raises(LLMError, match="refused"):
        _client("none", down).chat([], thinking=False)


def test_mock_llm_script():
    m = MockLLM(["a", LLMResponse("b", None, [("x", -1.0)], 0), RuntimeError("boom")])
    assert m.chat([], thinking=False).text == "a"
    assert m.chat([], thinking=True).token_logprobs == [("x", -1.0)]
    with pytest.raises(RuntimeError):
        m.chat([], thinking=False)
    assert len(m.calls) == 3 and m.calls[1]["thinking"] is True


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("TALLIES_MODEL", "tiny")
    monkeypatch.setenv("TALLIES_MODE", "full")
    s = Settings.from_env()
    assert s.model == "tiny" and s.mode == "full" and s.base_url.startswith("http://localhost:11434")


def test_settings_with_endpoint_ignores_blank_fields():
    base = Settings(api_key="env-key")
    s = base.with_endpoint(base_url=" https://api.example/v1 ", model="m1", api_key="", thinking_style="none")
    assert (s.base_url, s.model, s.api_key, s.thinking_style) == ("https://api.example/v1", "m1", "env-key", "none")
    assert base.with_endpoint(api_key="typed").api_key == "typed"
    assert base.with_endpoint() == base
