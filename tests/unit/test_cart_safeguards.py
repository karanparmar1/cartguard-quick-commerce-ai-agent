"""Journal, validation, parse and restore logic (no network)."""

from pathlib import Path

import pytest

from cartguard.cart.diff import format_line_diff
from cartguard.cart.journal import Journal
from cartguard.cart.models import CartLine, CartSnapshot, CartWriteError
from cartguard.cart.parse import parse_cart_response
from cartguard.cart.session import CartSession
from cartguard.cart.validate import validate_update_cart_args


def _instamart_snap() -> CartSnapshot:
    lines = (CartLine("spin_ab12", "sku_cd34", 2, "Milk"),)
    restore = {
        "items": [{"spinId": "spin_ab12", "skuId": "sku_cd34", "quantity": 2}],
        "selectedAddressId": "home12",
    }
    return CartSnapshot("swiggy_instamart", lines, restore, "home12")


def test_validate_instamart_rejects_bad_ids_and_huge_qty():
    with pytest.raises(CartWriteError, match="spinId"):
        validate_update_cart_args(
            "swiggy_instamart",
            {"items": [{"spinId": "x", "skuId": "sku_cd34", "quantity": 1}]},
        )
    with pytest.raises(CartWriteError, match="quantity"):
        validate_update_cart_args(
            "swiggy_instamart",
            {
                "items": [{"spinId": "spin_ab12", "skuId": "sku_cd34", "quantity": 1000}],
            },
        )


def test_parse_instamart_cart_and_round_trip_journal(tmp_path: Path):
    raw = {
        "items": [
            {
                "spinId": "spin_ab12",
                "skuId": "sku_cd34",
                "quantity": 1,
                "itemName": "Milk",
            }
        ],
        "selectedAddressDetails": {"id": "home12"},
    }
    snap = parse_cart_response("swiggy_instamart", raw)
    journal = Journal(tmp_path / "j")
    record = journal.save(snap, source_tool="get_cart")
    loaded = journal.load("swiggy_instamart", record.id)
    assert loaded.snapshot.fingerprint() == snap.fingerprint()


def test_diff_reports_line_changes():
    before = CartSnapshot("swiggy_instamart", (), {"items": []})
    after = _instamart_snap()
    assert any("added" in line for line in format_line_diff(before, after))


def test_session_restore_verifies_fingerprint(tmp_path: Path):
    import asyncio

    record = Journal(tmp_path / "j").save(_instamart_snap(), source_tool="get_cart")

    class FakeGateway:
        spec_id = "swiggy_instamart"

        def __init__(self):
            self.writes = 0

        async def read_cart(self):
            if self.writes == 0:
                return {"items": []}
            return {
                "items": [
                    {
                        "spinId": "spin_ab12",
                        "skuId": "sku_cd34",
                        "quantity": 2,
                        "itemName": "Milk",
                    }
                ]
            }

        async def write_cart(self, args):
            self.writes += 1
            return {}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

    from cartguard.config import Settings

    gw = FakeGateway()
    session = CartSession(Settings(provider="swiggy_instamart"), journal=Journal(tmp_path / "j"))
    session._gateway = gw
    session._owned_gateway = None
    result = asyncio.run(session.restore(record, verify=True))
    assert result.verified and gw.writes == 1
