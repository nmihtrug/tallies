"""Two-pass cascade: answer at once when a fast and a slow attempt agree, else fall back."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal


@dataclass
class CascadeResult:
    value: Any
    path: Literal["consensus", "fallback"]
    fast: Any
    slow: Any


def cascade(fast: Callable[[], Any], slow: Callable[[], Any], fallback: Callable[[Any, Any], Any],
            agree: Callable[[Any, Any], bool]) -> CascadeResult:
    a = fast()
    b = slow()
    if a is not None and b is not None and agree(a, b):
        return CascadeResult(a, "consensus", a, b)
    return CascadeResult(fallback(a, b), "fallback", a, b)
