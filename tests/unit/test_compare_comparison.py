from __future__ import annotations

from cartguard.compare.comparison import build_comparison, format_comparison, group_offers
from cartguard.compare.models import Offer, SearchResult
from cartguard.compare.ranking import rank_offers

NAMES = {"zepto": "Zepto", "swiggy_instamart": "Swiggy Instamart"}


def offer(name, price, provider, pack="500 ml", in_stock=True, pid=None):
    return Offer(
        provider=provider,
        product_id=pid or f"{provider}-{name}",
        name=name,
        price_paise=price,
        mrp_paise=max(price, 6000),  # same product, same MRP; only the selling price differs
        pack_text=pack,
        in_stock=in_stock,
    )


def results(*groups):
    out = []
    for provider, offers in groups:
        out.append(SearchResult(provider, tuple(offers)))
    return out


def test_ranking_puts_full_matches_before_weak_ones():
    ranked = rank_offers(
        [
            offer("Amul Dairy Whitener", 25500, "zepto", "500 g"),
            offer("Amul Taaza Milk", 2800, "zepto"),
        ],
        query="amul taaza milk",
    )
    assert [o.name for o in ranked] == ["Amul Taaza Milk", "Amul Dairy Whitener"]


def test_same_product_is_grouped_and_cheapest_found():
    c = build_comparison(
        results(
            ("zepto", [offer("Amul Taaza Milk", 2800, "zepto")]),
            ("swiggy_instamart", [offer("Amul Taaza Milk", 2500, "swiggy_instamart")]),
        ),
        "amul taaza milk",
    )
    (group,) = c.groups
    assert group.confidence == "exact"
    assert group.cheapest_in_stock().provider == "swiggy_instamart"
    assert group.spread_paise() == 300
    text = format_comparison(c, NAMES)
    assert "Swiggy Instamart, ₹3 less" in text
    assert "same product" in text


def test_out_of_stock_is_never_called_cheapest():
    c = build_comparison(
        results(
            ("zepto", [offer("Amul Taaza Milk", 2800, "zepto")]),
            (
                "swiggy_instamart",
                [offer("Amul Taaza Milk", 1000, "swiggy_instamart", in_stock=False)],
            ),
        ),
        "amul taaza milk",
    )
    (group,) = c.groups
    assert group.cheapest_in_stock().provider == "zepto"
    assert group.spread_paise() is None
    text = format_comparison(c, NAMES)
    assert "only Zepto in stock" in text
    assert "₹10 (out)" in text


def test_different_pack_sizes_stay_separate_rows():
    c = build_comparison(
        results(
            ("zepto", [offer("Amul Taaza Milk", 2800, "zepto", "500 ml")]),
            ("swiggy_instamart", [offer("Amul Taaza Milk", 5500, "swiggy_instamart", "1 L")]),
        ),
        "amul taaza milk",
    )
    assert len(c.groups) == 2
    assert all(g.confidence is None and g.spread_paise() is None for g in c.groups)
    assert "only on Zepto" in format_comparison(c, NAMES)


def test_unreadable_pack_is_not_grouped_but_still_shown():
    c = build_comparison(
        results(
            ("zepto", [offer("Amul Taaza Milk", 2800, "zepto", "")]),
            ("swiggy_instamart", [offer("Amul Taaza Milk", 2500, "swiggy_instamart", "")]),
        ),
        "amul taaza milk",
    )
    assert len(c.groups) == 2
    assert "₹28" in format_comparison(c, NAMES) and "₹25" in format_comparison(c, NAMES)


def test_weak_matches_are_listed_not_compared_and_not_dropped():
    c = build_comparison(
        results(("zepto", [offer("Amul Dairy Whitener", 25500, "zepto", "500 g")])),
        "amul taaza milk",
    )
    assert c.groups == () and len(c.others) == 1
    text = format_comparison(c, NAMES)
    assert "No product matched all the words" in text
    assert "1 other result(s)" in text


def test_footer_states_limits_and_location_caveat():
    text = format_comparison(build_comparison(results(("zepto", [])), "milk"), NAMES)
    assert "Item prices only" in text
    assert "same place" in text


def test_grouping_is_order_independent():
    a = offer("Amul Taaza Milk", 2800, "zepto")
    b = offer("Amul Taaza Milk", 2500, "swiggy_instamart")
    one = [(g.confidence, g.providers) for g in group_offers([a, b])]
    two = [(g.confidence, g.providers) for g in group_offers([b, a])]
    assert one == two


def test_duplicate_listings_in_one_app_use_the_cheapest_in_stock():
    c = build_comparison(
        results(
            (
                "zepto",
                [
                    offer("Amul Taaza Milk", 3000, "zepto", pid="a"),
                    offer("Amul Taaza Milk", 2800, "zepto", pid="b"),
                    offer("Amul Taaza Milk", 100, "zepto", pid="c", in_stock=False),
                ],
            ),
        ),
        "amul taaza milk",
    )
    (group,) = c.groups
    assert group.best_by_provider()["zepto"].price_paise == 2800
