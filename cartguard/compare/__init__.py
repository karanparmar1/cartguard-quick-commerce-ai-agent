"""Model-free price comparison: read-only access, exact money, honest unit prices."""

from .gateway import (
    AdapterUnavailable,
    GatewayError,
    NeedsAddressChoice,
    ReadOnlyGateway,
    ReadOnlyViolation,
)
from .models import Offer, SearchResult, format_rupees
from .quantity import PackSize, parse_pack
from .ranking import best_per_unit, rank_offers

__all__ = [
    "AdapterUnavailable",
    "GatewayError",
    "NeedsAddressChoice",
    "Offer",
    "PackSize",
    "ReadOnlyGateway",
    "ReadOnlyViolation",
    "SearchResult",
    "best_per_unit",
    "format_rupees",
    "parse_pack",
    "rank_offers",
]
