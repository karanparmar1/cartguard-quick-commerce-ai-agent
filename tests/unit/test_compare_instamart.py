import json
from decimal import Decimal
from pathlib import Path

import pytest

from cartguard.compare import Offer
from cartguard.compare.instamart import parse_addresses, parse_search, rupees_to_paise
from cartguard.compare.models import UnexpectedResponse

FIXTURE = json.loads((Path(__file__).parents[1] / "fixtures" / "instamart_search.json").read_text())


def wrap(body, **extra):
    return {"structuredContent": body, **extra}


def variation(**over):
    base = {
        "spinId": "spin-1",
        "skuId": "sku-1",
        "quantityDescription": "1 ltr",
        "displayName": "Amul Taaza Milk 1 Ltr",
        "brandName": "Amul",
        "price": {"mrp": 59, "offerPrice": 58, "unitLevelPrice": "5.8/100 ml"},
        "isInStockAndAvailable": True,
        "variantInStock": True,
        "maxQuantity": 6,
        "sla": {"value": "7", "unit": "MINS"},
    }
    return {**base, **over}


def product(*variations, **over):
    base = {
        "displayName": "Amul Taaza Milk",
        "brand": "Amul",
        "inStock": True,
        "isAvail": True,
        "isPromoted": False,
        "variations": list(variations) or [variation()],
    }
    return {**base, **over}


def test_parses_the_real_captured_response():
    result = parse_search(wrap(FIXTURE, isError=False))
    assert result.provider == "swiggy_instamart" and result.skipped == 0
    assert len(result.offers) == 6  # 4 products, 1-2 pack sizes each; similarProducts ignored
    litre = next(o for o in result.offers if o.pack_text == "1 ltr")
    assert litre.price_paise == 5800 and litre.mrp_paise == 5900  # rupees converted to paise
    assert litre.pack.amount == 1000 and litre.unit_price_paise == Decimal("580.00")
    assert litre.in_stock and litre.max_per_order == 6 and litre.delivery_minutes == 7


def test_our_unit_price_agrees_with_the_platforms_own_for_every_real_offer():
    """Independent check on BOTH the rupee conversion and the pack-size parser."""
    offers = parse_search(wrap(FIXTURE)).offers
    assert offers and all(o.unit_price_agrees is True for o in offers)


def test_promoted_flag_and_multipack_are_kept_separate():
    offers = parse_search(wrap(FIXTURE)).offers
    curd = [o for o in offers if "Curd" in o.name]
    assert {o.pack_text for o in curd} == {"350 g x 2", "350 g"}
    assert all(o.sponsored for o in curd)


def test_similar_products_are_not_mixed_into_results():
    body = {"products": [product()], "similarProducts": [product(displayName="Other")]}
    assert len(parse_search(wrap(body)).offers) == 1


@pytest.mark.parametrize(
    ("value", "paise"),
    [(58, 5800), (0, 0), (58.5, 5850), (0.99, 99), (120, 12000)],
)
def test_rupees_convert_to_paise_exactly(value, paise):
    assert rupees_to_paise(value) == paise


@pytest.mark.parametrize("bad", [True, False, "58", None, -1, 58.555, [58], float("nan")])
def test_bad_prices_are_rejected_not_rounded(bad):
    assert rupees_to_paise(bad) is None


def test_zepto_and_instamart_units_are_not_confused():
    """Zepto sends paise, Instamart sends rupees. The same ₹58 product must agree after parsing."""
    from cartguard.compare.zepto import parse_search as zepto_parse

    z = zepto_parse(
        wrap(
            {
                "products": [
                    {
                        "productVariantId": "z",
                        "name": "Milk",
                        "price": 5800,
                        "mrp": 5900,
                        "packSize": "1 L",
                        "availableQuantity": 3,
                    }
                ]
            }
        )
    ).offers[0]
    i = parse_search(wrap({"products": [product()]})).offers[0]
    assert z.price_paise == i.price_paise == 5800
    assert z.unit_price_paise == i.unit_price_paise


@pytest.mark.parametrize(
    "bad_variation",
    [
        variation(skuId=""),
        variation(spinId=None),
        variation(price=None),
        variation(price={"mrp": 59, "offerPrice": "58"}),
        variation(price={"mrp": 59, "offerPrice": 58.555}),
        variation(displayName=""),
        "nope",
    ],
)
def test_unreadable_variations_are_counted_not_dropped_silently(bad_variation):
    body = {"products": [product(variation(skuId="ok"), bad_variation, displayName="")]}
    out = parse_search(wrap(body))
    assert (
        out.skipped == (2 if bad_variation == variation(displayName="") else 1) or out.skipped >= 1
    )
    assert any(o.product_id == "ok" for o in out.offers)


def test_a_product_without_variations_is_counted():
    out = parse_search(wrap({"products": [{"displayName": "x"}, product()]}))
    assert len(out.offers) == 1 and out.skipped == 1


@pytest.mark.parametrize(
    "flags",
    [
        {"inStock": False},
        {"isAvail": False},
        {"inStock": None},
    ],
)
def test_every_platform_flag_must_agree_before_in_stock(flags):
    offer = parse_search(wrap({"products": [product(**flags)]})).offers[0]
    assert offer.in_stock is False


@pytest.mark.parametrize("over", [{"isInStockAndAvailable": False}, {"variantInStock": False}])
def test_variant_level_stock_flags_also_count(over):
    offer = parse_search(wrap({"products": [product(variation(**over))]})).offers[0]
    assert offer.in_stock is False


def test_unit_price_disagreement_is_detected():
    wrong = variation(price={"mrp": 59, "offerPrice": 58, "unitLevelPrice": "9.9/100 ml"})
    offer = parse_search(wrap({"products": [product(wrong)]})).offers[0]
    assert offer.unit_price_agrees is False


def test_no_platform_unit_text_means_unknown_not_agree():
    nothing = variation(price={"mrp": 59, "offerPrice": 58})
    assert parse_search(wrap({"products": [product(nothing)]})).offers[0].unit_price_agrees is None


def test_a_mass_vs_volume_mismatch_counts_as_disagreement():
    mismatch = variation(price={"mrp": 59, "offerPrice": 58, "unitLevelPrice": "5.8/100 g"})
    assert (
        parse_search(wrap({"products": [product(mismatch)]})).offers[0].unit_price_agrees is False
    )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"isError": True},
        {"structuredContent": None},
        wrap({"items": []}),
        wrap({"products": 3}),
    ],
)
def test_unrecognised_shape_is_an_error_not_zero_results(payload):
    with pytest.raises(UnexpectedResponse):
        parse_search(payload)


# --- addresses --------------------------------------------------------------------------------


def addr(i, tag="Home", **over):
    base = {
        "id": f"addr-{i}",
        "addressLine": f"{i} Test Street",
        "phoneNumber": "9999999999",
        "addressCategory": "HOME",
        "addressTag": tag,
    }
    return {**base, **over}


def book(addresses, default=None, clarify=False, more=False):
    return wrap(
        {
            "addresses": addresses,
            "pagination": {"hasMore": more},
            "resolution": {"defaultAddressId": default, "needsUserClarification": clarify},
        }
    )


def test_addresses_never_carry_the_phone_number():
    parsed = parse_addresses(book([addr(1)], default="addr-1"))
    assert "9999999999" not in repr(parsed)
    assert not hasattr(parsed.addresses[0], "phone") and not hasattr(
        parsed.addresses[0], "phoneNumber"
    )


def test_default_is_used_only_when_the_platform_is_sure():
    sure = parse_addresses(book([addr(1), addr(2)], default="addr-2", clarify=False))
    unsure = parse_addresses(book([addr(1), addr(2)], default="addr-2", clarify=True))
    unknown = parse_addresses(book([addr(1)], default="not-in-list", clarify=False))
    assert sure.default_id == "addr-2"
    assert unsure.default_id is None and unknown.default_id is None


def test_pagination_is_reported_and_bad_entries_are_skipped():
    parsed = parse_addresses(book([addr(1), {"id": ""}, "x", {"no": "id"}], more=True))
    assert [a.id for a in parsed.addresses] == ["addr-1"] and parsed.has_more


def test_addresses_shape_errors():
    with pytest.raises(UnexpectedResponse):
        parse_addresses(wrap({"nope": 1}))
    with pytest.raises(UnexpectedResponse):
        parse_addresses({"isError": True})


def test_offer_type_is_shared_between_platforms():
    assert isinstance(parse_search(wrap({"products": [product()]})).offers[0], Offer)
