"""Validate cart-write tool arguments before they reach the platform."""

from __future__ import annotations

import re
from typing import Any

from .models import CartWriteError

INSTAMART = "swiggy_instamart"
ZEPTO = "zepto"

_MAX_LINES = 50
_MAX_QTY = 99
_ID = re.compile(r"^[A-Za-z0-9_-]{4,128}$")


def validate_update_cart_args(provider: str, args: dict[str, Any]) -> dict[str, Any]:
    """Return a sanitised args dict or raise ``CartWriteError``."""
    if not isinstance(args, dict):
        raise CartWriteError("update_cart arguments must be an object")
    if provider == INSTAMART:
        return _validate_instamart(args)
    if provider == ZEPTO:
        return _validate_zepto(args)
    raise CartWriteError(f"no update_cart validator for {provider!r}")


def _validate_instamart(args: dict[str, Any]) -> dict[str, Any]:
    allowed = {"items", "selectedAddressId", "latitude", "longitude"}
    extra = set(args) - allowed
    if extra:
        raise CartWriteError(f"unexpected Instamart update_cart fields: {sorted(extra)}")
    items = args.get("items")
    if not isinstance(items, list):
        raise CartWriteError("Instamart update_cart requires an items array")
    if len(items) > _MAX_LINES:
        raise CartWriteError(f"Instamart cart has too many lines (max {_MAX_LINES})")
    clean_items: list[dict[str, Any]] = []
    for i, raw in enumerate(items):
        if not isinstance(raw, dict):
            raise CartWriteError(f"Instamart items[{i}] is not an object")
        spin = raw.get("spinId")
        sku = raw.get("skuId")
        qty = raw.get("quantity")
        if not isinstance(spin, str) or not _ID.match(spin):
            raise CartWriteError(f"Instamart items[{i}] has an invalid spinId")
        if not isinstance(sku, str) or not _ID.match(sku):
            raise CartWriteError(f"Instamart items[{i}] has an invalid skuId")
        if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1 or qty > _MAX_QTY:
            raise CartWriteError(f"Instamart items[{i}] quantity must be 1..{_MAX_QTY}")
        if set(raw) - {"spinId", "skuId", "quantity"}:
            raise CartWriteError(f"Instamart items[{i}] has unexpected fields")
        clean_items.append({"spinId": spin, "skuId": sku, "quantity": qty})
    out: dict[str, Any] = {"items": clean_items}
    addr = args.get("selectedAddressId")
    if addr is not None:
        if not isinstance(addr, str) or not _ID.match(addr):
            raise CartWriteError("selectedAddressId is invalid")
        out["selectedAddressId"] = addr
    for key in ("latitude", "longitude"):
        if key in args:
            val = args[key]
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                raise CartWriteError(f"{key} must be a number")
            out[key] = float(val)
    if "latitude" in out:
        if "longitude" not in out:
            raise CartWriteError("longitude is required with latitude")
        if not (-90 <= out["latitude"] <= 90 and -180 <= out["longitude"] <= 180):
            raise CartWriteError("latitude/longitude out of range")
    return out


def _validate_zepto(args: dict[str, Any]) -> dict[str, Any]:
    allowed = {"cartItems", "deviceId", "replaceCart"}
    extra = set(args) - allowed
    if extra:
        raise CartWriteError(f"unexpected Zepto update_cart fields: {sorted(extra)}")
    items = args.get("cartItems")
    if not isinstance(items, list):
        raise CartWriteError("Zepto update_cart requires a cartItems array")
    if len(items) > _MAX_LINES:
        raise CartWriteError(f"Zepto cart has too many lines (max {_MAX_LINES})")
    clean: list[dict[str, Any]] = []
    for i, raw in enumerate(items):
        if not isinstance(raw, dict):
            raise CartWriteError(f"Zepto cartItems[{i}] is not an object")
        variant = raw.get("productVariantId")
        store = raw.get("storeProductId")
        qty = raw.get("quantity")
        if not isinstance(variant, str) or not _ID.match(variant):
            raise CartWriteError(f"Zepto cartItems[{i}] has an invalid productVariantId")
        if not isinstance(store, str) or not _ID.match(store):
            raise CartWriteError(f"Zepto cartItems[{i}] has an invalid storeProductId")
        if not isinstance(qty, int) or isinstance(qty, bool) or qty < 0 or qty > _MAX_QTY:
            raise CartWriteError(f"Zepto cartItems[{i}] quantity must be 0..{_MAX_QTY}")
        if set(raw) - {"productVariantId", "storeProductId", "quantity"}:
            raise CartWriteError(f"Zepto cartItems[{i}] has unexpected fields")
        clean.append({"productVariantId": variant, "storeProductId": store, "quantity": qty})
    out: dict[str, Any] = {"cartItems": clean}
    if "deviceId" in args:
        dev = args["deviceId"]
        if not isinstance(dev, str) or not _ID.match(dev):
            raise CartWriteError("deviceId is invalid")
        out["deviceId"] = dev
    if "replaceCart" in args:
        if args["replaceCart"] is not True:
            raise CartWriteError("replaceCart must be true when set")
        out["replaceCart"] = True
    return out
