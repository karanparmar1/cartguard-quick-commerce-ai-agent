"""Parse pack sizes ("1 pack (500 ml)", "450 ml X 2", "12 x 100 g") into comparable amounts.

Rule: when a pack size is ambiguous, return ``None``. A missing unit price is honest; a wrong one
makes the user pay more while believing they saved. Different kinds (mass, volume, count) are
never converted into each other.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

Kind = Literal["mass", "volume", "count"]

# unit text -> (kind, factor to base unit: grams, millilitres, pieces)
_UNITS: dict[str, tuple[Kind, Decimal]] = {
    "kg": ("mass", Decimal(1000)),
    "kgs": ("mass", Decimal(1000)),
    "g": ("mass", Decimal(1)),
    "gm": ("mass", Decimal(1)),
    "gms": ("mass", Decimal(1)),
    "gram": ("mass", Decimal(1)),
    "grams": ("mass", Decimal(1)),
    "l": ("volume", Decimal(1000)),
    "ltr": ("volume", Decimal(1000)),
    "litre": ("volume", Decimal(1000)),
    "litres": ("volume", Decimal(1000)),
    "liter": ("volume", Decimal(1000)),
    "liters": ("volume", Decimal(1000)),
    "ml": ("volume", Decimal(1)),
    "pc": ("count", Decimal(1)),
    "pcs": ("count", Decimal(1)),
    "piece": ("count", Decimal(1)),
    "pieces": ("count", Decimal(1)),
    "unit": ("count", Decimal(1)),
    "units": ("count", Decimal(1)),
}
_NUM = r"(\d+(?:\.\d+)?)"
_UNIT_RE = "|".join(sorted(_UNITS, key=len, reverse=True))
_MEASURE = re.compile(rf"{_NUM}\s*({_UNIT_RE})\b", re.IGNORECASE)
_PACK_OF = re.compile(rf"pack\s+of\s+{_NUM}\b", re.IGNORECASE)
_TIMES_AFTER = re.compile(rf"^\s*[x×]\s*{_NUM}\b", re.IGNORECASE)
_TIMES_BEFORE = re.compile(rf"{_NUM}\s*[x×]\s*$", re.IGNORECASE)
_PACKS_BEFORE_PAREN = re.compile(
    rf"{_NUM}\s*(?:pack|packs|pc|pcs|piece|pieces)\s*\(", re.IGNORECASE
)


@dataclass(frozen=True)
class PackSize:
    kind: Kind
    amount: Decimal  # grams, millilitres or pieces, for the whole pack

    @property
    def unit_label(self) -> str:
        return {"mass": "100 g", "volume": "100 ml", "count": "piece"}[self.kind]


def parse_pack(text: str) -> PackSize | None:
    """Total amount in the pack, or ``None`` if it cannot be read without guessing."""
    if not text or not text.strip():
        return None
    lowered = text.lower()
    measures = list(_MEASURE.finditer(lowered))
    physical = [m for m in measures if _UNITS[m.group(2)][0] != "count"]

    if physical:
        if len(physical) > 1:
            return None  # "500 g (4 x 125 g)" and similar: do not guess which is the total
        m = physical[0]
        kind, factor = _UNITS[m.group(2)]
        amount = Decimal(m.group(1)) * factor
        multiplier = _multiplier(lowered, m)
        if multiplier is None:
            return None
        pre = _PACKS_BEFORE_PAREN.search(lowered)
        if pre and Decimal(pre.group(1)) != 1:
            return None  # "2 packs (500 ml)": unclear whether 500 ml is each or the total
        total = amount * multiplier
        return PackSize(kind, total) if total > 0 else None

    pack_of = _PACK_OF.search(lowered)
    if pack_of:
        count = Decimal(pack_of.group(1))
        return PackSize("count", count) if count > 0 else None
    if len(measures) == 1:
        m = measures[0]
        multiplier = _multiplier(lowered, m)
        if multiplier is None:
            return None
        total = Decimal(m.group(1)) * multiplier
        return PackSize("count", total) if total > 0 else None
    return None


_MULTIPLIER_TEXT = re.compile(rf"(?:{_NUM}\s*[x×]\s*|\s*[x×]\s*{_NUM}\b)", re.IGNORECASE)
_PACK_COUNT_TEXT = re.compile(rf"(?:pack\s+of\s+{_NUM}\b|{_NUM}\s*packs?\b)", re.IGNORECASE)


def strip_pack_text(text: str) -> str:
    """Remove sizes and multipliers ("500 ml", "x 2", "pack of 6") so only the name is left."""
    without = _MEASURE.sub(" ", text)
    without = _PACK_COUNT_TEXT.sub(" ", without)
    return _MULTIPLIER_TEXT.sub(" ", without)


def _multiplier(text: str, match: re.Match[str]) -> Decimal | None:
    """``450 ml x 2`` or ``2 x 450 ml`` -> 2. No multiplier -> 1. Both sides -> ambiguous."""
    after = _TIMES_AFTER.match(text[match.end() :])
    before = _TIMES_BEFORE.search(text[: match.start()])
    if after and before:
        return None
    found = after or before
    return Decimal(found.group(1)) if found else Decimal(1)
