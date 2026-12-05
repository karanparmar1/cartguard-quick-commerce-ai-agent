"""Plain data for comparison. All money is integer paise: no floats, no rounding surprises."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from .quantity import PackSize, parse_pack


class UnexpectedResponse(ValueError):
    """The platform answered in a shape we do not recognise. Never treated as 'no results'."""


def format_rupees(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    rupees, rem = divmod(abs(paise), 100)
    return f"{sign}₹{rupees}" if rem == 0 else f"{sign}₹{rupees}.{rem:02d}"


_PLATFORM_UNIT = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*/\s*100\s*(ml|g)\b", re.IGNORECASE)
_UNIT_TOLERANCE = Decimal("0.03")  # platforms round their per-unit text; 3% is generous


@dataclass(frozen=True)
class Offer:
    """One purchasable product on one platform, exactly as the platform reported it."""

    provider: str
    product_id: str  # opaque platform id; used later for cart operations, never shown
    name: str
    price_paise: int
    mrp_paise: int
    pack_text: str
    in_stock: bool
    brand: str = ""
    # Second platform id that cart writes need (Zepto storeProductId, Instamart spinId).
    secondary_id: str = ""
    available_quantity: int | None = None  # real stock count, only where the platform gives one
    max_per_order: int | None = None  # purchase limit, only where the platform gives one
    sponsored: bool = False
    delivery_minutes: int | None = None
    platform_unit_text: str = ""  # the platform's own per-unit text, kept for cross-checking

    @property
    def pack(self) -> PackSize | None:
        return parse_pack(self.pack_text)

    @property
    def discount_paise(self) -> int:
        return max(self.mrp_paise - self.price_paise, 0)

    @property
    def unit_price_paise(self) -> Decimal | None:
        """Price per 100 g, per 100 ml, or per piece. ``None`` when the pack is unreadable."""
        pack = self.pack
        if pack is None:
            return None
        per = Decimal(1) if pack.kind == "count" else Decimal(100)
        return (Decimal(self.price_paise) / pack.amount * per).quantize(Decimal("0.01"))

    @property
    def unit_label(self) -> str | None:
        pack = self.pack
        return pack.unit_label if pack else None

    @property
    def unit_price_agrees(self) -> bool | None:
        """Does OUR per-unit price match the platform's own text? ``None`` if it gave none.

        A disagreement means we misread the pack size or the platform's price. It is shown to
        the user instead of being trusted either way.
        """
        match = _PLATFORM_UNIT.match(self.platform_unit_text or "")
        pack, ours = self.pack, self.unit_price_paise
        if not match or pack is None or ours is None:
            return None
        wanted_kind = "mass" if match.group(2).lower() == "g" else "volume"
        if pack.kind != wanted_kind:
            return False
        theirs = Decimal(match.group(1)) * 100  # platform text is in rupees; ours is paise
        return abs(ours - theirs) <= theirs * _UNIT_TOLERANCE


@dataclass(frozen=True)
class SearchResult:
    provider: str
    offers: tuple[Offer, ...]
    skipped: int = 0  # entries the platform returned that we could not read (never hidden)
