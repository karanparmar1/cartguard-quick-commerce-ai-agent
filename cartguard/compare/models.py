"""Plain data for comparison. All money is integer paise: no floats, no rounding surprises."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .quantity import PackSize, parse_pack


def format_rupees(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    rupees, rem = divmod(abs(paise), 100)
    return f"{sign}₹{rupees}" if rem == 0 else f"{sign}₹{rupees}.{rem:02d}"


@dataclass(frozen=True)
class Offer:
    """One purchasable product on one platform, exactly as the platform reported it."""

    provider: str
    product_id: str  # opaque platform id; used later for cart operations, never shown
    name: str
    price_paise: int
    mrp_paise: int
    pack_text: str
    available_quantity: int
    sponsored: bool = False
    store_product_id: str = ""

    @property
    def pack(self) -> PackSize | None:
        return parse_pack(self.pack_text)

    @property
    def in_stock(self) -> bool:
        return self.available_quantity > 0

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


@dataclass(frozen=True)
class SearchResult:
    provider: str
    offers: tuple[Offer, ...]
    skipped: int = 0  # entries the platform returned that we could not read (never hidden)
