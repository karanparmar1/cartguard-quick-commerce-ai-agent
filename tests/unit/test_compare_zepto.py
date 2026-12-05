import pytest

from cartguard.compare import format_rupees
from cartguard.compare.zepto import UnexpectedResponse, parse_search


def product(**over):
    base = {
        "id": "v1",
        "productVariantId": "v1",
        "storeProductId": "s1",
        "name": "Amul Taaza Toned Fresh Milk | Pouch",
        "price": 2800,
        "mrp": 3000,
        "packSize": "1 pack (500 ml)",
        "availableQuantity": 7,
        "isAd": False,
    }
    return {**base, **over}


def result(*products):
    return {
        "content": [{"type": "text", "text": "ignored"}],
        "structuredContent": {"products": list(products)},
    }


def test_parses_the_shape_zepto_really_returns():
    out = parse_search(result(product()))
    (offer,) = out.offers
    assert (offer.provider, offer.product_id, offer.store_product_id) == ("zepto", "v1", "s1")
    assert offer.price_paise == 2800 and offer.mrp_paise == 3000
    assert offer.discount_paise == 200 and offer.in_stock and not offer.sponsored
    assert offer.pack.amount == 500 and str(offer.unit_price_paise) == "560.00"  # per 100 ml
    assert offer.unit_label == "100 ml"
    assert out.skipped == 0


def test_flags_sponsored_and_out_of_stock_without_hiding_them():
    out = parse_search(
        result(product(isAd=True), product(productVariantId="v2", availableQuantity=0))
    )
    assert [o.sponsored for o in out.offers] == [True, False]
    assert [o.in_stock for o in out.offers] == [True, False]


@pytest.mark.parametrize(
    "bad",
    [
        product(price="28"),  # string price
        product(price=True),  # bool is not money
        product(price=-1),
        product(availableQuantity=None),
        product(name=""),
        product(productVariantId="", id=""),
        "not a dict",
    ],
)
def test_malformed_items_are_counted_not_silently_dropped(bad):
    out = parse_search(result(product(productVariantId="ok"), bad))
    assert len(out.offers) == 1 and out.skipped == 1


def test_mrp_below_price_is_clamped_so_discount_is_never_negative():
    (offer,) = parse_search(result(product(price=3000, mrp=2000))).offers
    assert offer.mrp_paise == 3000 and offer.discount_paise == 0


@pytest.mark.parametrize(
    "payload",
    [{}, {"structuredContent": None}, {"structuredContent": {"items": []}}, {"isError": True}],
)
def test_unrecognised_shape_is_an_error_not_zero_results(payload):
    with pytest.raises(UnexpectedResponse):
        parse_search(payload)


def test_empty_product_list_is_a_real_empty_result():
    assert parse_search(result()).offers == ()


def test_money_is_formatted_exactly():
    assert [format_rupees(p) for p in (0, 2800, 2805, 99, -150)] == [
        "₹0",
        "₹28",
        "₹28.05",
        "₹0.99",
        "-₹1.50",
    ]
