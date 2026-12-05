"""Rank offers by what the shopper actually pays per unit. Pure, deterministic, no model."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from .models import Offer


def rank_offers(offers: Iterable[Offer]) -> list[Offer]:
    """In stock first; cheapest per unit first; unreadable pack sizes after readable ones.

    Offers with different unit kinds (grams vs millilitres vs pieces) are never compared by unit
    price; they keep a stable order by shelf price within their group. Sponsored items are flagged
    on the offer, never hidden or boosted.
    """

    def key(offer: Offer) -> tuple[int, int, str, Decimal, int, str]:
        pack = offer.pack
        unit = offer.unit_price_paise
        return (
            0 if offer.in_stock else 1,
            0 if unit is not None else 1,
            pack.kind if pack else "",
            unit if unit is not None else Decimal(0),
            offer.price_paise,
            offer.name.lower(),
        )

    return sorted(offers, key=key)


def best_per_unit(offers: Iterable[Offer], kind: str) -> Offer | None:
    """Cheapest in-stock offer per unit within one kind ('mass', 'volume' or 'count')."""
    candidates = [o for o in offers if o.in_stock and o.pack is not None and o.pack.kind == kind]
    return min(
        candidates,
        key=lambda o: (o.unit_price_paise or Decimal(0), o.price_paise, o.name.lower()),
        default=None,
    )
