"""Read Zepto's ``search_products`` response (shape observed live on 2026-12-05).

``structuredContent.products[]`` carries ``productVariantId``, ``storeProductId``, ``name``,
``price`` and ``mrp`` in paise, ``packSize`` text, ``availableQuantity`` and ``isAd``.
"""

from __future__ import annotations

from typing import Any

from .models import Offer, SearchResult

PROVIDER = "zepto"
SEARCH_TOOL = "search_products"


class UnexpectedResponse(ValueError):
    """The platform answered in a shape we do not recognise. Never treated as 'no results'."""


def search_args(query: str) -> dict[str, Any]:
    return {"query": query}


def parse_search(result: dict[str, Any]) -> SearchResult:
    if result.get("isError"):
        raise UnexpectedResponse("Zepto reported an error for the search")
    structured = result.get("structuredContent")
    products = structured.get("products") if isinstance(structured, dict) else None
    if not isinstance(products, list):
        raise UnexpectedResponse("Zepto search response has no 'products' list")

    offers: list[Offer] = []
    skipped = 0
    for item in products:
        offer = _parse_product(item)
        if offer is None:
            skipped += 1
        else:
            offers.append(offer)
    return SearchResult(provider=PROVIDER, offers=tuple(offers), skipped=skipped)


def _parse_product(item: Any) -> Offer | None:
    if not isinstance(item, dict):
        return None
    pid = item.get("productVariantId") or item.get("id")
    name = item.get("name")
    price, mrp = item.get("price"), item.get("mrp")
    stock = item.get("availableQuantity", 0)
    if not (isinstance(pid, str) and pid and isinstance(name, str) and name):
        return None
    # bool is an int subclass; a flag where a price should be is a malformed record.
    if not all(type(v) is int for v in (price, mrp, stock)):
        return None
    if price < 0 or mrp < 0 or stock < 0:
        return None
    return Offer(
        provider=PROVIDER,
        product_id=pid,
        store_product_id=str(item.get("storeProductId") or ""),
        name=name,
        price_paise=price,
        mrp_paise=mrp if mrp >= price else price,
        pack_text=str(item.get("packSize") or ""),
        available_quantity=stock,
        sponsored=item.get("isAd") is True,
    )
