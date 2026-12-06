"""Normalized cart state for snapshots and restore."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class CartWriteError(ValueError):
    """Cart write arguments or state are unsafe or invalid."""


@dataclass(frozen=True)
class CartLine:
    """One line in a cart. Ids are opaque platform identifiers (never shown to users by default)."""

    product_id: str  # spinId or productVariantId
    secondary_id: str  # skuId or storeProductId
    quantity: int
    label: str = ""  # item name for diffs only; may be empty

    def sort_key(self) -> tuple[str, str]:
        return (self.product_id, self.secondary_id)


@dataclass(frozen=True)
class CartSnapshot:
    provider: str
    lines: tuple[CartLine, ...]
    restore_args: dict[str, Any]  # exact payload for update_cart (provider-specific)
    address_id: str = ""

    @property
    def item_count(self) -> int:
        return sum(line.quantity for line in self.lines)

    def fingerprint(self) -> frozenset[tuple[str, str, int]]:
        return frozenset((ln.product_id, ln.secondary_id, ln.quantity) for ln in self.lines)
