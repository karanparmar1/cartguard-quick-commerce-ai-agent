"""Parse live cart responses into snapshots. Never invent lines."""

from __future__ import annotations

from typing import Any

from .models import CartLine, CartSnapshot, CartWriteError

INSTAMART = "swiggy_instamart"
ZEPTO = "zepto"


def parse_cart_response(provider: str, payload: dict[str, Any]) -> CartSnapshot:
    if provider == INSTAMART:
        return _parse_instamart(payload)
    if provider == ZEPTO:
        return _parse_zepto(payload)
    raise CartWriteError(f"no cart parser for provider {provider!r}")


def _parse_instamart(payload: dict[str, Any]) -> CartSnapshot:
    data = payload.get("data", payload) if isinstance(payload, dict) else {}
    if not isinstance(data, dict):
        raise CartWriteError("Instamart cart response is not an object")
    items = data.get("items")
    if not isinstance(items, list):
        raise CartWriteError("Instamart cart has no items list")
    address_id = ""
    addr = data.get("selectedAddressDetails")
    if isinstance(addr, dict) and addr.get("id"):
        address_id = str(addr["id"])
    lines: list[CartLine] = []
    restore_items: list[dict[str, Any]] = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        spin = raw.get("spinId")
        sku = raw.get("skuId")
        qty = raw.get("quantity")
        if not spin or not sku or not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
            continue
        name = str(raw.get("itemName") or raw.get("displayName") or "")
        variant = str(raw.get("itemVariant") or "")
        label = f"{name} {variant}".strip() or name
        lines.append(CartLine(str(spin), str(sku), qty, label))
        restore_items.append({"spinId": str(spin), "skuId": str(sku), "quantity": qty})
    restore: dict[str, Any] = {"items": restore_items}
    if address_id:
        restore["selectedAddressId"] = address_id
    return CartSnapshot(INSTAMART, tuple(lines), restore, address_id)


def _parse_zepto(payload: dict[str, Any]) -> CartSnapshot:
    if not isinstance(payload, dict):
        raise CartWriteError("Zepto cart response is not an object")
    items = payload.get("items")
    if not isinstance(items, list):
        raise CartWriteError("Zepto cart has no items list")
    lines: list[CartLine] = []
    cart_items: list[dict[str, Any]] = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        variant = raw.get("productVariantId")
        store = raw.get("storeProductId")
        qty = raw.get("quantity")
        if not variant or not store or not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
            continue
        label = str(raw.get("name") or raw.get("label") or "")
        lines.append(CartLine(str(variant), str(store), qty, label))
        cart_items.append(
            {
                "productVariantId": str(variant),
                "storeProductId": str(store),
                "quantity": qty,
            }
        )
    restore = {"cartItems": cart_items, "replaceCart": True}
    return CartSnapshot(ZEPTO, tuple(lines), restore)
