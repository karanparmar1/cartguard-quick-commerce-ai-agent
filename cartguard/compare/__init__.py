"""Model-free price comparison: read-only access, exact money, honest unit prices."""

from .comparison import Comparison, MatchGroup, build_comparison, format_comparison
from .gateway import (
    AdapterUnavailable,
    GatewayError,
    NeedsAddressChoice,
    ReadOnlyGateway,
    ReadOnlyViolation,
)
from .matching import relevance, same_product
from .models import Offer, SearchResult, format_rupees
from .quantity import PackSize, parse_pack
from .ranking import best_per_unit, rank_offers

__all__ = [
    "Comparison",
    "MatchGroup",
    "AdapterUnavailable",
    "GatewayError",
    "NeedsAddressChoice",
    "Offer",
    "PackSize",
    "ReadOnlyGateway",
    "ReadOnlyViolation",
    "SearchResult",
    "best_per_unit",
    "build_comparison",
    "format_comparison",
    "format_rupees",
    "parse_pack",
    "rank_offers",
    "relevance",
    "same_product",
]
