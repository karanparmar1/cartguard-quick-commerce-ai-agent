from decimal import Decimal

import pytest

from cartguard.compare import parse_pack


@pytest.mark.parametrize(
    ("text", "kind", "amount"),
    [
        ("1 pack (500 ml)", "volume", 500),
        ("450 ml X 2", "volume", 900),  # real Zepto string
        ("2 x 450 ml", "volume", 900),
        ("1 L", "volume", 1000),
        ("1.5 litres", "volume", 1500),
        ("1 pc (1 L)", "volume", 1000),  # real Zepto string
        ("500 g", "mass", 500),
        ("1 kg", "mass", 1000),
        ("12 x 100 g", "mass", 1200),
        ("6 pcs", "count", 6),
        ("Pack of 12", "count", 12),
        ("1 pack (6 pcs)", "count", 6),
    ],
)
def test_reads_real_pack_strings(text, kind, amount):
    pack = parse_pack(text)
    assert pack is not None
    assert (pack.kind, pack.amount) == (kind, Decimal(amount))


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "1 pack",  # nothing to compare
        "assorted",
        "500 g (4 x 125 g)",  # two physical measures: which is the total?
        "2 packs (500 ml)",  # is 500 ml each or the total?
        "2 x 450 ml x 3",  # multiplier on both sides
        "0 g",
    ],
)
def test_ambiguous_or_empty_is_unknown_never_guessed(text):
    assert parse_pack(text) is None


def test_kinds_are_never_converted_into_each_other():
    litre, kilo = parse_pack("1 L"), parse_pack("1 kg")
    assert litre.kind != kilo.kind
