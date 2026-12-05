from cartguard.compare import Offer, best_per_unit, rank_offers


def offer(name, price, pack, stock=5, **kw):
    return Offer(
        provider="zepto",
        product_id=name,
        name=name,
        price_paise=price,
        mrp_paise=price,
        pack_text=pack,
        in_stock=stock > 0,
        available_quantity=stock,
        **kw,
    )


def test_cheapest_per_unit_beats_cheapest_shelf_price():
    small, big = offer("small", 1800, "200 ml"), offer("big", 8000, "1 L")
    assert [o.name for o in rank_offers([small, big])] == ["big", "small"]  # 800 vs 900 per 100 ml


def test_out_of_stock_goes_last_and_is_still_listed():
    cheap_gone = offer("gone", 100, "1 L", stock=0)
    dear = offer("dear", 9000, "1 L")
    assert [o.name for o in rank_offers([cheap_gone, dear])] == ["dear", "gone"]


def test_unreadable_pack_sorts_after_readable_ones():
    assert [
        o.name for o in rank_offers([offer("mystery", 1, "assorted"), offer("ok", 9000, "1 L")])
    ] == [
        "ok",
        "mystery",
    ]


def test_ranking_is_deterministic_regardless_of_input_order():
    items = [offer("b", 2800, "500 ml"), offer("a", 2800, "500 ml"), offer("c", 3000, "500 ml")]
    assert rank_offers(items) == rank_offers(reversed(items))


def test_sponsored_is_flagged_but_never_boosted():
    sponsored, organic = offer("ad", 9000, "1 L", sponsored=True), offer("org", 8000, "1 L")
    assert [o.name for o in rank_offers([sponsored, organic])] == ["org", "ad"]


def test_best_per_unit_never_mixes_kinds_or_picks_out_of_stock():
    items = [
        offer("milk", 7000, "1 L"),
        offer("rice", 6000, "1 kg"),
        offer("gone", 1, "1 L", stock=0),
    ]
    assert best_per_unit(items, "volume").name == "milk"
    assert best_per_unit(items, "mass").name == "rice"
    assert best_per_unit(items, "count") is None
