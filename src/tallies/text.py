"""Text folding for accent-insensitive matching (Vietnamese and English)."""

from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")
_WORD = re.compile(r"\w+")


def fold(s: str) -> str:
    """Lowercase, strip diacritics (đ -> d) and collapse whitespace."""
    s = str(s).replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return _WS.sub(" ", s.lower()).strip()


def tokens(s: str) -> list[str]:
    """Folded word tokens; punctuation and dashes separate tokens."""
    return [t for t in _WORD.findall(fold(s).replace("_", " "))]
