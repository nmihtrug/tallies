"""A small OpenAI-compatible chat client (Ollama, vLLM, or any compatible server) and a scripted mock."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import httpx

from tallies.config import Settings

_THINK = re.compile(r"<think>(.*?)</think>", re.S)


class LLMError(Exception):
    pass


@dataclass
class LLMResponse:
    text: str
    reasoning: str | None
    token_logprobs: list[tuple[str, float]] | None
    elapsed_ms: int


class LLMClient(Protocol):
    def chat(self, messages: list[dict], *, thinking: bool, json_mode: bool = False, logprobs: int = 0,
             max_tokens: int = 2048, temperature: float = 0.0) -> LLMResponse: ...


class OpenAICompatClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.s = settings
        headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
        self._http = httpx.Client(base_url=settings.base_url.rstrip("/"), headers=headers,
                                  timeout=settings.request_timeout_s, transport=transport)

    def chat(self, messages: list[dict], *, thinking: bool, json_mode: bool = False, logprobs: int = 0,
             max_tokens: int = 2048, temperature: float = 0.0) -> LLMResponse:
        body: dict = {"model": self.s.model, "messages": messages, "max_tokens": max_tokens,
                      "temperature": temperature}
        if self.s.thinking_style == "ollama" and not thinking:
            body["reasoning_effort"] = "none"
        elif self.s.thinking_style == "vllm":
            body["chat_template_kwargs"] = {"enable_thinking": thinking}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if logprobs:
            body["logprobs"] = True
            body["top_logprobs"] = logprobs
        t0 = time.monotonic()
        try:
            r = self._http.post("/chat/completions", json=body)
        except httpx.HTTPError as e:
            raise LLMError(f"{type(e).__name__}: {e}") from e
        if r.status_code >= 400:
            raise LLMError(f"HTTP {r.status_code}: {r.text[:300]}")
        try:
            text, reasoning, top = _parse_choice(r.json())
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMError(f"unexpected response ({type(e).__name__}): {r.text[:300]}") from e
        return LLMResponse(text, reasoning, top, int((time.monotonic() - t0) * 1000))


def _parse_choice(body: dict) -> tuple[str, str | None, list[tuple[str, float]] | None]:
    choice = body["choices"][0]
    msg = choice["message"]
    text = msg.get("content") or ""
    if not isinstance(text, str):
        raise TypeError(f"message content is {type(text).__name__}, expected text")
    reasoning = msg.get("reasoning_content") or msg.get("reasoning")
    inline = _THINK.findall(text)
    if inline:
        text = _THINK.sub("", text)
        reasoning = "\n".join(x for x in [reasoning, *inline] if x)
    top = None
    content = (choice.get("logprobs") or {}).get("content") or []
    if content:
        top = [(str(t["token"]), float(t["logprob"])) for t in content[0].get("top_logprobs") or []]
    return text, reasoning, top


Script = list | Callable[[list[dict], bool], "str | LLMResponse"]


class MockLLM:
    """Replays scripted outputs: a str, an LLMResponse, or an Exception (raised) per call."""

    def __init__(self, script: Script):
        self.script = script
        self.calls: list[dict] = []
        self._i = 0

    def chat(self, messages: list[dict], *, thinking: bool, json_mode: bool = False, logprobs: int = 0,
             max_tokens: int = 2048, temperature: float = 0.0) -> LLMResponse:
        self.calls.append({"messages": messages, "thinking": thinking, "json_mode": json_mode,
                           "logprobs": logprobs, "max_tokens": max_tokens, "temperature": temperature})
        if callable(self.script):
            out = self.script(messages, thinking)
        else:
            if self._i >= len(self.script):
                raise LLMError("MockLLM script exhausted")
            out = self.script[self._i]
            self._i += 1
        if isinstance(out, BaseException):
            raise out
        if isinstance(out, LLMResponse):
            return out
        return LLMResponse(str(out), None, None, 0)
