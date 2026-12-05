"""Rank offers by what the shopper actually pays per unit. Pure, deterministic, no model."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from .matching import relevance
from .models import Offer

_TIER = {"full": 0, "partial": 1, "none": 2}


def rank_offers(offers: Iterable[Offer], query: str | None = None) -> list[Offer]:
    """Best word match first (when a query is given), then in stock, then cheapest per unit.

    Unreadable pack sizes come after readable ones.

    Offers with different unit kinds (grams vs millilitres vs pieces) are never compared by unit
    price; they keep a stable order by shelf price within their group. Sponsored items are flagged
    on the offer, never hidden or boosted. Weak word matches are ranked after strong ones, never
    dropped.
    """

    def key(offer: Offer) -> tuple[int, int, int, str, Decimal, int, str]:
        pack = offer.pack
        unit = offer.unit_price_paise
        return (
            _TIER[relevance(query, offer)] if query else 0,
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
