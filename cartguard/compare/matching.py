"""Deterministic product matching. No model, no network.

Two jobs, both written to fail safe:

1. ``relevance``: does an offer fit what the user typed? Platform search is fuzzy and returns
   unrelated items (a dairy whitener for "amul taaza milk"). Weak matches are kept but ranked
   after strong ones and labelled; they are never hidden or silently dropped.
2. ``same_product``: are two offers from different apps the same product? A wrong "yes" makes
   the user believe they save money, so the rule is strict: same readable pack size and the same
   words in the name. Anything less is "not the same" and shown separately.

There is no shared SKU or barcode across Indian quick-commerce apps, so names are all we have.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Literal

from .models import Offer
from .quantity import strip_pack_text

Relevance = Literal["full", "partial", "none"]
Confidence = Literal["exact", "likely"]

_STOPWORDS = frozenset({"a", "an", "and", "by", "for", "in", "of", "pack", "the", "with", "x"})
# Marketing words that do not change what the product is. Anything else that differs is a
# different product: "toned", "gold", "salted", and also "fresh" or "pouch" (a fresh pouch and a
# long-life carton of the same brand are different products with different prices).
_NEUTRAL = frozenset({"new"})
_MRP_TOLERANCE = 10  # percent; the same product printed with a very different MRP is not the same
_WORD = re.compile(r"[a-z0-9]+")
_TYPO_RATIO = 0.8  # search typos: "panner" ~ "paneer"
_SAME_RATIO = 0.88  # two platforms spelling one word differently: "taaza" ~ "taza"
_MIN_FUZZY_LEN = 4  # never fuzzy-match short words ("milk" vs "mill")


def tokens(text: str) -> frozenset[str]:
    """Lower-cased words of a name with sizes, multipliers and filler removed."""
    words = _WORD.findall(strip_pack_text(text.lower()))
    return frozenset(_singular(w) for w in words if w not in _STOPWORDS)


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _close(a: str, b: str, ratio: float) -> bool:
    if a == b:
        return True
    if len(a) < _MIN_FUZZY_LEN or len(b) < _MIN_FUZZY_LEN:
        return False
    return SequenceMatcher(None, a, b).ratio() >= ratio


def _covered(word: str, pool: frozenset[str], ratio: float) -> bool:
    return any(_close(word, other, ratio) for other in pool)


def relevance(query: str, offer: Offer) -> Relevance:
    """``full``: every word the user typed is in the offer. ``partial``: some. ``none``: none."""
    wanted = tokens(query)
    if not wanted:
        return "full"
    have = tokens(f"{offer.name} {offer.brand}")
    hits = sum(1 for word in wanted if _covered(word, have, _TYPO_RATIO))
    if hits == len(wanted):
        return "full"
    return "partial" if hits else "none"


def same_product(a: Offer, b: Offer) -> Confidence | None:
    """``exact``, ``likely`` or ``None`` (not provably the same). Never guesses."""
    pack_a, pack_b = a.pack, b.pack
    if pack_a is None or pack_b is None or pack_a != pack_b:
        return None
    words_a, words_b = tokens(a.name), tokens(b.name)
    if not words_a or not words_b:
        return None
    if a.brand and b.brand and tokens(a.brand) != tokens(b.brand):
        return None
    verdict = _name_verdict(words_a, words_b)
    if verdict is None or not _mrp_disagrees(a, b):
        return verdict
    # Same words but clearly different MRP: probably a different variant. Keep it only as a
    # "check this" suggestion, and drop a spelling-only match entirely.
    return "likely" if verdict == "exact" else None


def _name_verdict(words_a: frozenset[str], words_b: frozenset[str]) -> Confidence | None:
    if words_a == words_b:
        return "exact"
    core_a, core_b = words_a - _NEUTRAL, words_b - _NEUTRAL
    if core_a == core_b:
        return "likely"
    if not core_a or not core_b:
        return None
    only_a = {w for w in core_a if not _covered(w, core_b, _SAME_RATIO)}
    only_b = {w for w in core_b if not _covered(w, core_a, _SAME_RATIO)}
    return "likely" if not only_a and not only_b else None


def _mrp_disagrees(a: Offer, b: Offer) -> bool:
    if a.mrp_paise <= 0 or b.mrp_paise <= 0:
        return False
    high, low = max(a.mrp_paise, b.mrp_paise), min(a.mrp_paise, b.mrp_paise)
    return (high - low) * 100 > high * _MRP_TOLERANCE
