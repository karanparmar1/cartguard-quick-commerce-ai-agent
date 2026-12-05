"""Product matching must fail safe: a wrong 'same product' is worse than a missed one."""

from __future__ import annotations

import pytest

from cartguard.compare.matching import relevance, same_product, tokens
from cartguard.compare.models import Offer


def offer(
    name, pack="500 ml", provider="zepto", brand="", price=5500, in_stock=True, pid="1", mrp=None
):
    return Offer(
        provider=provider,
        product_id=pid,
        name=name,
        price_paise=price,
        mrp_paise=price if mrp is None else mrp,
        pack_text=pack,
        in_stock=in_stock,
        brand=brand,
    )


def test_tokens_drop_sizes_multipliers_and_filler():
    assert tokens("Amul Taaza Milk 1 Ltr") == {"amul", "taaza", "milk"}
    assert tokens("Amul Taaza Milk (500 ml x 4)") == {"amul", "taaza", "milk"}
    assert tokens("Eggs - pack of 6") == {"egg"}


@pytest.mark.parametrize(
    ("query", "name", "expected"),
    [
        ("amul taaza milk", "Amul Taaza Milk 1 Ltr", "full"),
        ("amul taaza milk", "Amul Taaza Milky Milk", "full"),
        ("amul taaza milk", "Amul Dairy Whitener", "partial"),
        ("amul taaza milk", "Tata Salt", "none"),
        ("panner", "Amul Fresh Paneer", "full"),  # typo tolerated
        ("milk", "Milkshake Chocolate", "none"),  # short words are never fuzzy-matched
        ("amul milk 500 ml", "Amul Gold Milk 1 Ltr", "full"),  # sizes are not words
    ],
)
def test_relevance(query, name, expected):
    assert relevance(query, offer(name)) == expected


def test_relevance_uses_brand_field_too():
    assert relevance("amul butter", offer("Salted Butter", brand="Amul")) == "full"


def test_empty_query_words_do_not_exclude_everything():
    assert relevance("500 ml", offer("Anything")) == "full"


def test_same_product_exact_across_apps():
    a = offer("Amul Taaza Toned Milk", "500 ml", provider="zepto")
    b = offer("Amul Taaza Toned Milk", "1 pack (500 ml)", provider="swiggy_instamart")
    assert same_product(a, b) == "exact"


def test_same_product_likely_with_neutral_or_spelling_difference():
    base = offer("Amul Taaza Milk")
    assert same_product(base, offer("New Amul Taaza Milk")) == "likely"
    assert same_product(base, offer("Amul Taza Milk")) == "likely"


@pytest.mark.parametrize(
    "other",
    [
        "Amul Gold Milk",  # different variant
        "Amul Taaza Toned Milk",  # extra variant word
        "Amul Milk",  # missing word
        "Mother Dairy Taaza Milk",  # different brand
        "Amul Taaza Milk | Pouch",  # packaging differs: not filler
        "Amul Taaza Fresh Milk",  # fresh vs long-life is a different product
    ],
)
def test_different_variants_are_never_matched(other):
    assert same_product(offer("Amul Taaza Milk"), offer(other)) is None


def test_different_or_unreadable_pack_never_matches():
    assert same_product(offer("Amul Taaza Milk", "500 ml"), offer("Amul Taaza Milk", "1 L")) is None
    assert same_product(offer("Amul Taaza Milk", "500 ml"), offer("Amul Taaza Milk", "")) is None
    assert (
        same_product(offer("Amul Taaza Milk", "500 ml"), offer("Amul Taaza Milk", "500 g")) is None
    )


def test_multipack_is_not_the_single_pack():
    single = offer("Amul Taaza Milk", "500 ml")
    four = offer("Amul Taaza Milk", "500 ml x 4")
    assert same_product(single, four) is None


def test_known_brands_that_disagree_never_match_even_with_same_words():
    a = offer("Classic Biscuits", "100 g", brand="Britannia")
    b = offer("Classic Biscuits", "100 g", brand="Parle")
    assert same_product(a, b) is None


def test_real_live_case_fresh_pouch_vs_carton_is_not_matched():
    """Seen live 2026-12-05: Zepto fresh pouch (MRP 30) vs Instamart 'Toned Milk' (MRP 40)."""
    zepto = offer("Amul Taaza Toned Fresh Milk | Pouch", "1 pack (500 ml)", price=2800, mrp=3000)
    instamart = offer("Amul Taaza Toned Milk", "500 ml", "swiggy_instamart", price=4000, mrp=4000)
    assert same_product(zepto, instamart) is None


def test_clearly_different_mrp_downgrades_exact_and_rejects_likely():
    cheap = offer("Amul Taaza Milk", mrp=3000)
    dear = offer("Amul Taaza Milk", provider="swiggy_instamart", mrp=4000)
    assert same_product(cheap, dear) == "likely"
    spelled = offer("Amul Taza Milk", provider="swiggy_instamart", mrp=4000)
    assert same_product(cheap, spelled) is None
    close = offer("Amul Taaza Milk", provider="swiggy_instamart", mrp=3100)
    assert same_product(cheap, close) == "exact"
