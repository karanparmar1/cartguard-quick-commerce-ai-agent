"""Read Swiggy Instamart responses (shapes observed live on 2026-12-05, read-only).

Prices are WHOLE RUPEES here (₹58 is ``58``), unlike Zepto where they are paise. They are converted
to paise exactly; a price that would need fractional paise is rejected, never rounded.

Search results are products with ``variations[]`` (pack sizes); each variation becomes one Offer.
``similarProducts`` are the platform's suggestions, not matches, and are deliberately ignored.
Saved addresses carry a phone number, which is dropped here and can never reach logs or output.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from .models import Offer, SearchResult, UnexpectedResponse

PROVIDER = "swiggy_instamart"
SEARCH_TOOL = "search_products"
ADDRESS_TOOL = "get_addresses"


@dataclass(frozen=True)
class SavedAddress:
    id: str
    tag: str  # "Home", "Work", ...
    category: str
    line: str


@dataclass(frozen=True)
class AddressBook:
    addresses: tuple[SavedAddress, ...]
    default_id: str | None  # only set when the platform says no clarification is needed
    has_more: bool = False


def search_args(query: str, address_id: str) -> dict[str, Any]:
    return {"query": query, "addressId": address_id}


def address_args(near: tuple[float, float] | None) -> dict[str, Any]:
    if near is None:
        return {}
    return {"latitude": near[0], "longitude": near[1]}


def _structured(result: dict[str, Any], what: str) -> dict[str, Any]:
    if result.get("isError"):
        raise UnexpectedResponse(f"Instamart reported an error for {what}")
    structured = result.get("structuredContent")
    if not isinstance(structured, dict):
        raise UnexpectedResponse(f"Instamart {what} response has no structured content")
    return structured


def parse_addresses(result: dict[str, Any]) -> AddressBook:
    body = _structured(result, "addresses")
    raw = body.get("addresses")
    if not isinstance(raw, list):
        raise UnexpectedResponse("Instamart addresses response has no 'addresses' list")
    addresses = tuple(
        SavedAddress(
            id=a["id"],
            tag=str(a.get("addressTag") or ""),
            category=str(a.get("addressCategory") or ""),
            line=str(a.get("addressLine") or ""),
        )
        for a in raw
        if isinstance(a, dict) and isinstance(a.get("id"), str) and a["id"]
    )
    resolution = body.get("resolution") if isinstance(body.get("resolution"), dict) else {}
    default = resolution.get("defaultAddressId")
    known = {a.id for a in addresses}
    confident = (
        isinstance(default, str)
        and default in known
        and resolution.get("needsUserClarification") is False
    )
    pagination = body.get("pagination") if isinstance(body.get("pagination"), dict) else {}
    return AddressBook(
        addresses=addresses,
        default_id=default if confident else None,
        has_more=pagination.get("hasMore") is True,
    )


def rupees_to_paise(value: Any) -> int | None:
    """Exact conversion. ``None`` for booleans, non-numbers, negatives and fractional paise."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        paise = Decimal(str(value)) * 100
    except InvalidOperation:
        return None
    if not paise.is_finite() or paise < 0 or paise != paise.to_integral_value():
        return None  # NaN / infinity / negative / fractional paise
    return int(paise)


def parse_search(result: dict[str, Any]) -> SearchResult:
    body = _structured(result, "search")
    products = body.get("products")
    if not isinstance(products, list):
        raise UnexpectedResponse("Instamart search response has no 'products' list")

    offers: list[Offer] = []
    skipped = 0
    for product in products:
        variations = product.get("variations") if isinstance(product, dict) else None
        if not isinstance(variations, list):
            skipped += 1
            continue
        for variation in variations:
            offer = _parse_variation(product, variation)
            if offer is None:
                skipped += 1
            else:
                offers.append(offer)
    return SearchResult(provider=PROVIDER, offers=tuple(offers), skipped=skipped)


def _parse_variation(product: dict[str, Any], variation: Any) -> Offer | None:
    if not isinstance(variation, dict):
        return None
    sku, spin = variation.get("skuId"), variation.get("spinId")
    name = variation.get("displayName") or product.get("displayName")
    price_block = variation.get("price")
    if not isinstance(price_block, dict):
        return None
    price = rupees_to_paise(price_block.get("offerPrice"))
    mrp = rupees_to_paise(price_block.get("mrp"))
    if price is None or mrp is None:
        return None
    if not (isinstance(sku, str) and sku and isinstance(spin, str) and spin):
        return None
    if not (isinstance(name, str) and name):
        return None
    # Every flag the platform gives must agree before we call it purchasable.
    flags = (
        product.get("inStock"),
        product.get("isAvail"),
        variation.get("isInStockAndAvailable"),
        variation.get("variantInStock"),
    )
    limit = variation.get("maxQuantity")
    return Offer(
        provider=PROVIDER,
        product_id=sku,
        secondary_id=spin,
        name=name,
        brand=str(variation.get("brandName") or product.get("brand") or ""),
        price_paise=price,
        mrp_paise=max(mrp, price),
        pack_text=str(variation.get("quantityDescription") or ""),
        in_stock=all(flag is True for flag in flags),
        max_per_order=limit if type(limit) is int and limit > 0 else None,
        sponsored=product.get("isPromoted") is True,
        delivery_minutes=_minutes(variation.get("sla")),
        platform_unit_text=str(price_block.get("unitLevelPrice") or ""),
    )


def _minutes(sla: Any) -> int | None:
    if not isinstance(sla, dict) or str(sla.get("unit", "")).upper() != "MINS":
        return None
    try:
        value = int(str(sla.get("value")))
    except ValueError:
        return None
    return value if value > 0 else None
