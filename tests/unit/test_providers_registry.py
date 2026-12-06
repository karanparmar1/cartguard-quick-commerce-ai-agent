"""Registry behaviour and the conformance suite every provider must pass."""

import pytest

from cartguard.providers import (
    ProviderUnavailableError,
    UnknownProviderError,
    get_provider,
    list_providers,
    normalize_provider_id,
)
from cartguard.providers.base import RISKY_NAME_TOKENS

RUNNABLE = [p for p in list_providers() if p.is_runnable]

# Reviewed snapshots. Changing an allowlist must be a deliberate edit of these sets too.
EXPECTED_SAFE = {
    "zepto": {
        "get_past_order_items",
        "search_products",
        "search_multiple_products",
        "get_product_details",
        "get_location_serviceability",
        "list_saved_addresses",
        "list_order_history",
        "select_store",
        "select_saved_address",
        "view_cart",
        "update_cart",
    },
    "swiggy_instamart": {
        "get_addresses",
        "your_go_to_items",
        "search_products",
        "get_cart",
        "update_cart",
    },
}
# Money / order tools that must be on each provider's forbidden list.
MUST_FORBID = {
    "zepto": {
        "create_order",
        "create_wallet_order",
        "create_upi_reserve_pay_order",
        "create_online_payment_order",
    },
    "swiggy_instamart": {
        "checkout",
        "confirm_order",
        "get_payment_options",
        "check_payment_status",
    },
}


def test_registry_contains_all_known_platforms():
    ids = {p.id for p in list_providers()}
    assert ids == {"zepto", "swiggy_instamart", "bigbasket", "blinkit"}


def test_only_zepto_and_instamart_can_run_today():
    assert {p.id for p in RUNNABLE} == {"zepto", "swiggy_instamart"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("zepto", "zepto"),
        ("ZEPTO", "zepto"),
        (" Zepto ", "zepto"),
        ("instamart", "swiggy_instamart"),
        ("swiggy", "swiggy_instamart"),
        ("swiggy-instamart", "swiggy_instamart"),
        ("Swiggy Instamart", "swiggy_instamart"),
    ],
)
def test_ids_and_aliases_normalise(raw, expected):
    assert normalize_provider_id(raw) == expected
    assert get_provider(raw).id == expected


def test_unknown_provider_fails_closed_with_helpful_message():
    with pytest.raises(UnknownProviderError) as exc:
        get_provider("instamrt")
    assert "zepto" in str(exc.value) and "swiggy_instamart" in str(exc.value)
    assert "blinkit" not in str(exc.value)  # not runnable, so not offered
    assert "bigbasket" not in str(exc.value)


def test_bigbasket_is_planned_until_its_tools_are_reviewed():
    with pytest.raises(ProviderUnavailableError) as exc:
        get_provider("bigbasket")
    message = str(exc.value).lower()
    assert "mcp.bigbasket.com" in message and "classified" in message
    spec = next(p for p in list_providers() if p.id == "bigbasket")
    assert spec.safe_tools == () and spec.read_only_tools == ()  # no tool name is ever guessed


def test_blinkit_is_planned_and_explains_why():
    with pytest.raises(ProviderUnavailableError) as exc:
        get_provider("blinkit")
    message = str(exc.value)
    assert (
        "no official remote MCP" in message.lower() or "no official remote mcp" in message.lower()
    )
    assert "blinkit.com/llms.txt" in message
    assert "reverse-engineered" in message


@pytest.mark.parametrize("spec", RUNNABLE, ids=lambda s: s.id)
class TestConformance:
    """Any new provider is automatically held to these rules."""

    def test_allowlist_matches_reviewed_snapshot(self, spec):
        assert set(spec.safe_tools) == EXPECTED_SAFE[spec.id]

    def test_money_tools_are_explicitly_forbidden(self, spec):
        assert MUST_FORBID[spec.id] <= spec.forbidden_tools

    def test_no_overlap_and_no_duplicates(self, spec):
        assert not set(spec.safe_tools) & spec.forbidden_tools
        assert len(spec.safe_tools) == len(set(spec.safe_tools))

    def test_no_risky_names_on_allowlist(self, spec):
        assert not [t for t in spec.safe_tools if any(k in t for k in RISKY_NAME_TOKENS)]

    def test_url_is_https_and_host_pinned(self, spec):
        assert spec.mcp_url.startswith("https://")
        assert any(f"//{h}/" in spec.mcp_url for h in spec.allowed_hosts)

    def test_has_playbook_and_honest_verification_note(self, spec):
        assert "HOW TO PREPARE A CART" in spec.playbook
        assert spec.verification

    def test_unverified_providers_are_labelled_experimental(self, spec):
        if "NOT yet" in spec.verification:
            assert spec.status == "experimental"

    def test_create_order_style_tools_never_allowed(self, spec):
        assert "create_order" not in spec.safe_tools
        assert "checkout" not in spec.safe_tools


def test_instamart_replace_cart_semantics_are_guarded_and_explained():
    spec = get_provider("swiggy_instamart")
    assert spec.preconditions == {"update_cart": ("get_cart",)}
    assert "REPLACES THE ENTIRE CART" in spec.playbook
    assert "get_cart first" in spec.playbook


def test_zepto_update_cart_requires_view_cart_first():
    assert get_provider("zepto").preconditions == {"update_cart": ("view_cart",)}


def test_instamart_tool_catalogue_matches_the_live_server():
    """All 17 tools seen live (16 documented + 1 found on 2026-12-05) are classified."""
    documented = {
        "create_address",
        "delete_address",
        "get_addresses",
        "search_products",
        "your_go_to_items",
        "clear_cart",
        "get_cart",
        "update_cart",
        "check_payment_status",
        "confirm_order",
        "get_payment_options",
        "checkout",
        "get_delivery_status",
        "get_orders",
        "track_order",
        "report_error",
        "add_gift_pack_to_cart",  # undocumented; found live and blocked
    }
    assert get_provider("swiggy_instamart").classified_tools == documented


def test_unreviewed_instamart_gift_tool_is_blocked_not_allowlisted():
    spec = get_provider("swiggy_instamart")
    assert "add_gift_pack_to_cart" in spec.forbidden_tools
    assert "add_gift_pack_to_cart" not in spec.safe_tools


def test_zepto_catalogue_matches_live_server_check():
    """Matches the 23 tools observed on the live Zepto server on 2026-12-05."""
    assert len(get_provider("zepto").classified_tools) == 23


READ_ONLY_SNAPSHOT = {
    "zepto": {
        "search_products",
        "search_multiple_products",
        "get_product_details",
        "get_location_serviceability",
        "list_saved_addresses",
        "view_cart",
    },
    "swiggy_instamart": {"get_addresses", "search_products", "get_cart"},
}


@pytest.mark.parametrize("spec", RUNNABLE, ids=lambda s: s.id)
class TestReadOnlyConformance:
    """The comparison path may only ever read. Changing this set needs a deliberate PR."""

    def test_read_only_tools_match_reviewed_snapshot(self, spec):
        assert set(spec.read_only_tools) == READ_ONLY_SNAPSHOT[spec.id]

    def test_read_only_is_a_subset_of_the_allowlist(self, spec):
        assert set(spec.read_only_tools) <= set(spec.safe_tools)

    def test_read_only_never_contains_a_write_or_selection_tool(self, spec):
        from cartguard.providers import WRITE_NAME_TOKENS

        assert not [t for t in spec.read_only_tools if any(w in t for w in WRITE_NAME_TOKENS)]
        assert "update_cart" not in spec.read_only_tools
