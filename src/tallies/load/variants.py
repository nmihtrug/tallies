"""Merge spelling variants of the same value ("ca phe sua" -> "Cà phê sữa")."""

from __future__ import annotations

import re
from collections import Counter

from rapidfuzz import fuzz

from tallies.text import fold

MAX_DISTINCT = 500
_DIGITS = re.compile(r"\d+")


MIN_FUZZY_TOKEN = 4
_PUNCT = re.compile(r"[\W_]+")


def _plain(s: str) -> bool:
    """True when the text carries no Vietnamese accents (it equals its own folded form, ignoring case)."""
    return fold(s) == " ".join(s.lower().split())


def _tok_same(x: str, y: str, threshold: int) -> bool:
    if x.lower() == y.lower():
        return True
    fx, fy = fold(x), fold(y)
    if fx == fy:
        # Accents tell words apart in Vietnamese (Hùng / Hưng, bò / bơ): only an unaccented spelling may merge.
        return _plain(x) or _plain(y)
    return min(len(fx), len(fy)) >= MIN_FUZZY_TOKEN and fuzz.ratio(fx, fy) >= threshold


def _same(a: str, b: str, threshold: int) -> bool:
    """Same value written differently: spacing, case, missing accents, or a typo in a long word.

    Short tokens must match exactly so that names like "Van An" and "Van Anh" never merge, and two spellings
    that both carry accents never merge when the accents differ.
    """
    if " ".join(a.lower().split()) == " ".join(b.lower().split()):
        return True
    ta, tb = a.split(), b.split()
    if len(ta) != len(tb):
        if _PUNCT.sub("", fold(a)) == _PUNCT.sub("", fold(b)):
            return _plain(a) or _plain(b)
        return False
    return all(_tok_same(x, y, threshold) for x, y in zip(ta, tb))


def cluster_variants(values: list[str], threshold: int = 90) -> dict[str, str]:
    """Map each variant spelling to the most frequent spelling of its cluster."""
    counts = Counter(v for v in values if isinstance(v, str) and v.strip())
    distinct = list(counts)
    if len(distinct) < 2 or len(distinct) > MAX_DISTINCT:
        return {}
    folded = [fold(v) for v in distinct]
    digits = [_DIGITS.findall(f) for f in folded]
    parent = list(range(len(distinct)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(distinct)):
        for j in range(i + 1, len(distinct)):
            if digits[i] != digits[j]:
                continue
            if _same(distinct[i], distinct[j], threshold):
                parent[find(i)] = find(j)

    clusters: dict[int, list[str]] = {}
    for i, v in enumerate(distinct):
        clusters.setdefault(find(i), []).append(v)
    mapping = {}
    for members in clusters.values():
        if len(members) < 2:
            continue
        canon = max(members, key=lambda v: (counts[v], -distinct.index(v)))
        mapping.update({v: canon for v in members if v != canon})
    return mapping
